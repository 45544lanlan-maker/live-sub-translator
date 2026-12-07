import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.StandardCopyOption;

public class SubtitlePublisher {
    private final Path targetFile;
    private final Path tempFile;

    public SubtitlePublisher(Path targetFile) {
        this.targetFile = targetFile;
        this.tempFile = targetFile.resolveSibling(targetFile.getFileName() + ".tmp");
    }

    public void publish(String segmentId, String state, String sourceLang, String targetLang,
                        String sourceText, String translatedText) throws IOException {
        String json = String.format("""
                                    {
                                      "type": "subtitle",
                                      "segmentId": "%s",
                                      "state": "%s",
                                      "sourceLang": "%s",
                                      "targetLang": "%s",
                                      "sourceText": "%s",
                                      "translatedText": "%s",
                                      "timestamp": %d
                                    }""",
            escapeJson(segmentId),
            escapeJson(state),
            escapeJson(sourceLang),
            escapeJson(targetLang),
            escapeJson(sourceText),
            escapeJson(translatedText),
            System.currentTimeMillis()
        );

        Files.createDirectories(targetFile.getParent());
        Files.write(tempFile, json.getBytes(StandardCharsets.UTF_8));
        try {
            Files.move(tempFile, targetFile, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (IOException e) {
            Files.move(tempFile, targetFile, StandardCopyOption.REPLACE_EXISTING);
        }
    }

    private String escapeJson(String text) {
        if (text == null) return "";
        return text.replace("\\", "\\\\")
                   .replace("\"", "\\\"")
                   .replace("\n", "\\n")
                   .replace("\r", "\\r");
    }

    public static void main(String[] args) throws Exception {
        Path liveSubPath = Paths.get("windows-client", "live-sub.json");
        SubtitlePublisher publisher = new SubtitlePublisher(liveSubPath);

        System.out.println("開始推送模擬字幕至: " + liveSubPath.toAbsolutePath());

        publisher.publish("seg-0001", "interim", "ja", "zh-TW",
            "ちょっと待って…", "等一下……");
        Thread.sleep(1200);

        publisher.publish("seg-0001", "interim", "ja", "zh-TW",
            "ちょっと待って、さっきのプレイ", "等一下，剛剛那波操作");
        Thread.sleep(1200);

        publisher.publish("seg-0001", "final", "ja", "zh-TW",
            "ちょっと待って、さっきのプレイもう一回見たい！", "等一下，剛剛那波操作想再看一次！");
        Thread.sleep(2500);

        publisher.publish("seg-0002", "interim", "en", "zh-TW",
            "If we push mid right now...", "如果我們現在直接推中路……");
        Thread.sleep(1200);

        publisher.publish("seg-0002", "final", "en", "zh-TW",
            "If we push mid right now, they won't have time to reset.", "如果我們現在直接推中路，他們會來不及重整陣型。");

        System.out.println("模擬推送完成。");
    }
}
