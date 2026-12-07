import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.PrintStream;
import java.net.InetSocketAddress;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.time.Duration;

public class WebClientServer {
    public static void main(String[] args) throws Exception {
        System.setOut(new PrintStream(System.out, true, StandardCharsets.UTF_8));
        Path webDir = Paths.get("web-client").toAbsolutePath();
        HttpClient httpClient = HttpClient.newBuilder()
                .version(HttpClient.Version.HTTP_1_1)
                .connectTimeout(Duration.ofSeconds(5))
                .build();

        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 8000), 0);

        server.createContext("/", (HttpExchange ex) -> {
            String reqPath = ex.getRequestURI().getPath();
            if ("/".equals(reqPath)) reqPath = "/index.html";
            Path file = webDir.resolve(reqPath.substring(1)).normalize();
            if (!file.startsWith(webDir) || !Files.exists(file) || Files.isDirectory(file)) {
                ex.sendResponseHeaders(404, -1);
                ex.close();
                return;
            }
            byte[] bytes = Files.readAllBytes(file);
            ex.getResponseHeaders().set("Content-Type", "text/html; charset=utf-8");
            ex.sendResponseHeaders(200, bytes.length);
            try (OutputStream os = ex.getResponseBody()) { os.write(bytes); }
        });

        server.createContext("/api/chat", (HttpExchange ex) -> {
            if (!"POST".equalsIgnoreCase(ex.getRequestMethod())) {
                ex.sendResponseHeaders(405, -1);
                ex.close();
                return;
            }
            byte[] reqBody = ex.getRequestBody().readAllBytes();
            try {
                HttpRequest req = HttpRequest.newBuilder()
                        .uri(URI.create("http://127.0.0.1:11434/api/chat"))
                        .header("Content-Type", "application/json")
                        .timeout(Duration.ofSeconds(20))
                        .POST(HttpRequest.BodyPublishers.ofByteArray(reqBody))
                        .build();
                HttpResponse<InputStream> resp = httpClient.send(req, HttpResponse.BodyHandlers.ofInputStream());
                ex.getResponseHeaders().set("Content-Type", "application/x-ndjson; charset=utf-8");
                ex.sendResponseHeaders(resp.statusCode(), 0); // 0 = 啟用即時串流分塊傳輸
                try (InputStream is = resp.body(); OutputStream os = ex.getResponseBody()) {
                    byte[] buf = new byte[512];
                    int n;
                    while ((n = is.read(buf)) != -1) {
                        os.write(buf, 0, n);
                        os.flush();
                    }
                }
            } catch (Exception e) {
                byte[] err = ("{\"error\":\"Ollama 連線失敗: " + e.getMessage() + "\"}").getBytes(StandardCharsets.UTF_8);
                ex.getResponseHeaders().set("Content-Type", "application/json; charset=utf-8");
                ex.sendResponseHeaders(502, err.length);
                try (OutputStream os = ex.getResponseBody()) { os.write(err); }
            }
        });

        server.start();
        System.out.println("瀏覽器 WebGPU 逐字串流翻譯伺服器已啟動: http://127.0.0.1:8000 (按 Ctrl + C 結束)");
    }
}