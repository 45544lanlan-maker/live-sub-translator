import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpHandler;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.PrintStream;
import java.net.InetSocketAddress;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.ByteBuffer;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.InvalidPathException;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.StandardCopyOption;
import java.time.Duration;
import java.util.Map;
import java.util.concurrent.Executors;

public class WebClientServer {
    private static final int PORT = 8000;
    private static final int MAX_CHAT_BYTES = 256 * 1024;
    private static final int MAX_SUBTITLE_BYTES = 16 * 1024;
    private static final Object LIVE_SUB_LOCK = new Object();

    private static final Map<String, String> MIME = Map.of(
            "html", "text/html; charset=utf-8",
            "js", "text/javascript; charset=utf-8",
            "mjs", "text/javascript; charset=utf-8",
            "css", "text/css; charset=utf-8",
            "json", "application/json; charset=utf-8",
            "svg", "image/svg+xml",
            "png", "image/png",
            "ico", "image/x-icon",
            "wasm", "application/wasm");

    @SuppressWarnings("ConvertToTryWithResources")
    public static void main(String[] args) throws Exception {
        System.setOut(new PrintStream(System.out, true, StandardCharsets.UTF_8));

        Path webDir = Paths.get("web-client").toAbsolutePath().normalize();
        Path liveSub = resolveLiveSubPath();
        Path liveSubTmp = liveSub.resolveSibling(liveSub.getFileName() + ".tmp");

        String ollamaBase = env("OLLAMA_API_URL", "http://127.0.0.1:11434");
        while (ollamaBase.endsWith("/")) {
            ollamaBase = ollamaBase.substring(0, ollamaBase.length() - 1);
        }
        URI chatUri = URI.create(ollamaBase + "/api/chat");

        try {
            Files.deleteIfExists(liveSub);
            Files.deleteIfExists(liveSubTmp);
        } catch (IOException e) {
            System.err.println("[Warning] Cannot clear old subtitle file: " + e.getMessage());
        }

        HttpClient httpClient = HttpClient.newBuilder()
                .version(HttpClient.Version.HTTP_1_1)
                .connectTimeout(Duration.ofSeconds(5))
                .build();

        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", PORT), 0);
        server.setExecutor(Executors.newCachedThreadPool());

        server.createContext("/", guarded(ex -> {
            String method = ex.getRequestMethod();
            boolean head = "HEAD".equalsIgnoreCase(method);
            if (!head && !"GET".equalsIgnoreCase(method)) {
                sendEmpty(ex, 405);
                return;
            }

            String reqPath = ex.getRequestURI().getPath();
            if (reqPath == null || "/".equals(reqPath)) {
                reqPath = "/index.html";
            }

            Path file;
            try {
                file = webDir.resolve(reqPath.substring(1)).normalize();
            } catch (InvalidPathException e) {
                sendEmpty(ex, 404);
                return;
            }
            if (!file.startsWith(webDir) || !Files.isRegularFile(file) || isPrivateDir(webDir.relativize(file))) {
                sendEmpty(ex, 404);
                return;
            }

            byte[] bytes = Files.readAllBytes(file);
            ex.getResponseHeaders().set("Content-Type", mimeOf(file));
            ex.getResponseHeaders().set("Cache-Control", "no-store");
            if (head) {
                ex.sendResponseHeaders(200, -1);
                ex.close();
                return;
            }
            ex.sendResponseHeaders(200, bytes.length);
            try (OutputStream os = ex.getResponseBody()) {
                os.write(bytes);
            }
        }));

        server.createContext("/api/chat", guarded(ex -> {
            if (!"POST".equalsIgnoreCase(ex.getRequestMethod())) {
                sendEmpty(ex, 405);
                return;
            }
            if (!isAllowedPost(ex)) {
                sendEmpty(ex, 403);
                return;
            }

            byte[] reqBody = readLimited(ex.getRequestBody(), MAX_CHAT_BYTES);
            if (reqBody == null) {
                sendEmpty(ex, 413);
                return;
            }

            boolean headersSent = false;
            try {
                HttpRequest req = HttpRequest.newBuilder()
                        .uri(chatUri)
                        .header("Content-Type", "application/json")
                        .timeout(Duration.ofSeconds(90))
                        .POST(HttpRequest.BodyPublishers.ofByteArray(reqBody))
                        .build();
                HttpResponse<InputStream> resp = httpClient.send(req, HttpResponse.BodyHandlers.ofInputStream());
                ex.getResponseHeaders().set("Content-Type", "application/x-ndjson; charset=utf-8");
                ex.sendResponseHeaders(resp.statusCode(), 0);
                headersSent = true;
                try (InputStream is = resp.body(); OutputStream os = ex.getResponseBody()) {
                    byte[] buf = new byte[512];
                    int n;
                    while ((n = is.read(buf)) != -1) {
                        os.write(buf, 0, n);
                        os.flush();
                    }
                }
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                if (headersSent) {
                    ex.close();
                } else {
                    sendJson(ex, 502, "{\"error\":\"Ollama connection failed: " + jsonEscape(describe(e)) + "\"}");
                }
            } catch (IOException e) {
                if (headersSent) {
                    ex.close();
                } else {
                    sendJson(ex, 502, "{\"error\":\"Ollama connection failed: " + jsonEscape(describe(e)) + "\"}");
                }
            }
        }));

        server.createContext("/api/subtitle", guarded(ex -> {
            if (!"POST".equalsIgnoreCase(ex.getRequestMethod())) {
                sendEmpty(ex, 405);
                return;
            }
            if (!isAllowedPost(ex)) {
                sendEmpty(ex, 403);
                return;
            }

            byte[] body = readLimited(ex.getRequestBody(), MAX_SUBTITLE_BYTES);
            if (body == null) {
                sendEmpty(ex, 413);
                return;
            }

            String text;
            try {
                text = StandardCharsets.UTF_8.newDecoder()
                        .onMalformedInput(CodingErrorAction.REPORT)
                        .onUnmappableCharacter(CodingErrorAction.REPORT)
                        .decode(ByteBuffer.wrap(body)).toString().trim();
            } catch (IOException e) {
                sendJson(ex, 400, "{\"error\":\"body must be UTF-8\"}");
                return;
            }
            if (!(text.startsWith("{") && text.endsWith("}"))) {
                sendJson(ex, 400, "{\"error\":\"body must be a JSON object\"}");
                return;
            }

            try {
                writeLiveSub(liveSub, liveSubTmp, text.getBytes(StandardCharsets.UTF_8));
                sendEmpty(ex, 204);
            } catch (IOException e) {
                sendJson(ex, 500, "{\"error\":\"" + jsonEscape(describe(e)) + "\"}");
            }
        }));

        server.start();
        System.out.println("Local server started: http://127.0.0.1:" + PORT);
        System.out.println("  Ollama : " + chatUri);
        System.out.println("  Subtitle: " + liveSub);
    }

    private static String env(String name, String fallback) {
        String value = System.getenv(name);
        return (value == null || value.isBlank()) ? fallback : value.trim();
    }

    private static Path resolveLiveSubPath() {
        String custom = System.getenv("LIVE_SUB_PATH");
        Path path = (custom == null || custom.isBlank())
                ? Paths.get("windows-client", "live-sub.json")
                : Paths.get(custom.trim());
        return path.toAbsolutePath().normalize();
    }

    private static HttpHandler guarded(HttpHandler inner) {
        return ex -> {
            try (ex) {
                String host = ex.getRequestHeaders().getFirst("Host");
                if (host == null
                        || !(host.equalsIgnoreCase("127.0.0.1:" + PORT)
                        || host.equalsIgnoreCase("localhost:" + PORT))) {
                    sendEmpty(ex, 403);
                    return;
                }
                inner.handle(ex);
            } catch (Exception e) {
                System.err.println("[Error] " + ex.getRequestURI() + ": " + e.getMessage());
                e.printStackTrace(System.err);
            }
        };
    }

    private static boolean isAllowedPost(HttpExchange ex) {
        String contentType = ex.getRequestHeaders().getFirst("Content-Type");
        if (contentType == null || !contentType.toLowerCase().startsWith("application/json")) {
            return false;
        }
        String origin = ex.getRequestHeaders().getFirst("Origin");
        if (origin == null) {
            return true;
        }
        return origin.equalsIgnoreCase("http://127.0.0.1:" + PORT)
                || origin.equalsIgnoreCase("http://localhost:" + PORT);
    }

    private static byte[] readLimited(InputStream input, int max) throws IOException {
        byte[] data = input.readNBytes(max + 1);
        return data.length > max ? null : data;
    }

    private static boolean isPrivateDir(Path relative) {
        if (relative.getNameCount() == 0) {
            return false;
        }
        String first = relative.getName(0).toString().toLowerCase();
        return first.equals("src") || first.equals("out");
    }

    private static String mimeOf(Path file) {
        String name = file.getFileName().toString();
        int dot = name.lastIndexOf('.');
        String extension = dot < 0 ? "" : name.substring(dot + 1).toLowerCase();
        return MIME.getOrDefault(extension, "application/octet-stream");
    }

    private static void writeLiveSub(Path target, Path tmp, byte[] data) throws IOException {
        synchronized (LIVE_SUB_LOCK) {
            Files.createDirectories(target.getParent());
            Files.write(tmp, data);
            IOException last = null;
            for (int i = 0; i < 8; i++) {
                try {
                    try {
                        Files.move(tmp, target,
                                StandardCopyOption.ATOMIC_MOVE,
                                StandardCopyOption.REPLACE_EXISTING);
                    } catch (AtomicMoveNotSupportedException e) {
                        Files.move(tmp, target, StandardCopyOption.REPLACE_EXISTING);
                    }
                    return;
                } catch (IOException e) {
                    last = e;
                    try {
                        Thread.sleep(15);
                    } catch (InterruptedException ie) {
                        Thread.currentThread().interrupt();
                        break;
                    }
                }
            }
            throw last != null ? last : new IOException("write interrupted");
        }
    }

    private static void sendEmpty(HttpExchange ex, int status) throws IOException {
        ex.sendResponseHeaders(status, -1);
        ex.close();
    }

    private static void sendJson(HttpExchange ex, int status, String json) throws IOException {
        byte[] body = json.getBytes(StandardCharsets.UTF_8);
        ex.getResponseHeaders().set("Content-Type", "application/json; charset=utf-8");
        ex.sendResponseHeaders(status, body.length);
        try (OutputStream os = ex.getResponseBody()) {
            os.write(body);
        }
    }

    private static String describe(Exception e) {
        String message = e.getMessage();
        return (message == null || message.isBlank()) ? e.getClass().getSimpleName() : message;
    }

    private static String jsonEscape(String value) {
        StringBuilder result = new StringBuilder(value.length() + 8);
        for (char c : value.toCharArray()) {
            switch (c) {
                case '"':
                    result.append("\\\"");
                    break;
                case '\\':
                    result.append("\\\\");
                    break;
                case '\n':
                    result.append("\\n");
                    break;
                case '\r':
                    result.append("\\r");
                    break;
                case '\t':
                    result.append("\\t");
                    break;
                default:
                    if (c < 0x20) {
                        result.append(String.format("\\u%04x", (int) c));
                    } else {
                        result.append(c);
                    }
                    break;
            }
        }
        return result.toString();
    }
}
