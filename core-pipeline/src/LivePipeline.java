import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Paths;
import java.time.Duration;
import java.util.Base64;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import javax.sound.sampled.Mixer;

public class LivePipeline {

    // 語音活動偵測 (VAD) 參數
    private static final double SPEECH_RMS_THRESHOLD = 0.015; // 說話音量門檻
    private static final long SILENCE_FINAL_MS = 700;         // 停頓超過 700ms 視為句尾定稿
    private static final long INTERIM_INTERVAL_MS = 900;      // 說話期間每 900ms 更新一次草稿
    private static final int MAX_SEGMENT_SECONDS = 12;        // 單句最長 12 秒強制斷句

    private final SubtitlePublisher publisher;
    private final HttpClient httpClient;
    private final String geminiApiKey;
    private final String targetLang;

    private final ByteArrayOutputStream speechBuffer = new ByteArrayOutputStream();
    private boolean inSpeech = false;
    private long lastVoiceTimeMs = 0;
    private long lastInterimTimeMs = 0;
    private int segmentCounter = 0;

    public LivePipeline(SubtitlePublisher publisher, String targetLang) {
        this.publisher = publisher;
        this.targetLang = targetLang;
        this.geminiApiKey = System.getenv("GEMINI_API_KEY");
        this.httpClient = HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(10))
                .build();
    }

    public synchronized void onAudioChunk(byte[] pcmData, int length, double rms) {
        long now = System.currentTimeMillis();

        if (rms >= SPEECH_RMS_THRESHOLD) {
            if (!inSpeech) {
                inSpeech = true;
                segmentCounter++;
                speechBuffer.reset();
                lastInterimTimeMs = now;
            }
            lastVoiceTimeMs = now;
            speechBuffer.write(pcmData, 0, length);

            int maxBytes = (int) (AudioCapture.SAMPLE_RATE * 2 * MAX_SEGMENT_SECONDS);
            if (speechBuffer.size() >= maxBytes) {
                flushSegment(true);
            } else if (now - lastInterimTimeMs >= INTERIM_INTERVAL_MS) {
                lastInterimTimeMs = now;
                flushSegment(false);
            }
        } else if (inSpeech) {
            // 句間短暫換氣仍納入音訊，避免尾音被切斷
            speechBuffer.write(pcmData, 0, length);
            if (now - lastVoiceTimeMs >= SILENCE_FINAL_MS) {
                flushSegment(true);
            }
        }
    }

    private void flushSegment(boolean isFinal) {
        byte[] pcmSnapshot = speechBuffer.toByteArray();
        String segId = String.format("seg-%04d", segmentCounter);

        if (isFinal) {
            inSpeech = false;
            speechBuffer.reset();
        }

        // 忽略過短的雜訊脈衝（小於 0.25 秒）
        if (pcmSnapshot.length < 8000) {
            return;
        }

        double durationSec = pcmSnapshot.length / (AudioCapture.SAMPLE_RATE * 2.0);

        if (geminiApiKey == null || geminiApiKey.isBlank()) {
            // 無金鑰測試模式：驗證 VAD 斷句與置頂視窗即時連動
            String state = isFinal ? "final" : "interim";
            String srcText = String.format("[VAD 偵測語音片段 %.1f 秒]", durationSec);
            String trnText = isFinal
                    ? String.format("（句尾定稿 #%d）已擷取 %.1f 秒語音，設定 GEMINI_API_KEY 即可顯示即時翻譯", segmentCounter, durationSec)
                    : String.format("（辨識中 #%d）正在聆聽影片語音（%.1f 秒）…", segmentCounter, durationSec);
            try {
                publisher.publish(segId, state, "auto", targetLang, srcText, trnText);
                System.out.printf("[%s] %s -> %s%n", state.toUpperCase(), segId, trnText);
            } catch (IOException e) {
                System.err.println("寫入字幕失敗: " + e.getMessage());
            }
            return;
        }

        // 有設定 GEMINI_API_KEY 時，非同步送出語音辨識與翻譯（避免阻塞音訊擷取執行緒）
        Thread worker = new Thread(() -> processWithGemini(segId, isFinal, pcmSnapshot), "asr-worker-" + segId);
        worker.setDaemon(true);
        worker.start();
    }

    private void processWithGemini(String segId, boolean isFinal, byte[] pcmBytes) {
        try {
            byte[] wavBytes = wrapPcmAsWav(pcmBytes, (int) AudioCapture.SAMPLE_RATE, 1, 16);
            String base64Audio = Base64.getEncoder().encodeToString(wavBytes);

            String prompt = "Transcribe the speech in this audio accurately in its original language, "
                    + "then translate it naturally into " + targetLang + ". "
                    + "Return ONLY two lines without markdown or labels:\n"
                    + "Line 1: original transcript\n"
                    + "Line 2: translated text";

            String requestBody = "{"
                    + "\"contents\":[{\"parts\":["
                    + "{\"text\":\"" + escapeJson(prompt) + "\"},"
                    + "{\"inline_data\":{\"mime_type\":\"audio/wav\",\"data\":\"" + base64Audio + "\"}}"
                    + "]}]"
                    + "}";

            String url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=" + geminiApiKey;
            HttpRequest request = HttpRequest.newBuilder()
                    .uri(URI.create(url))
                    .header("Content-Type", "application/json")
                    .timeout(Duration.ofSeconds(15))
                    .POST(HttpRequest.BodyPublishers.ofString(requestBody, StandardCharsets.UTF_8))
                    .build();

            HttpResponse<String> response = httpClient.send(request, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
            if (response.statusCode() != 200) {
                System.err.println("API 回應錯誤 (" + response.statusCode() + "): " + response.body());
                return;
            }

            String text = extractTextFromGeminiResponse(response.body());
            if (text.isBlank()) return;

            String[] lines = text.trim().split("\\r?\\n", 2);
            String sourceText = lines[0].trim();
            String translatedText = (lines.length > 1) ? lines[1].trim() : sourceText;
            String state = isFinal ? "final" : "interim";

            publisher.publish(segId, state, "auto", targetLang, sourceText, translatedText);
            System.out.printf("[%s] %s | %s -> %s%n", state.toUpperCase(), segId, sourceText, translatedText);
        } catch (Exception e) {
            System.err.println("辨識翻譯失敗: " + e.getMessage());
        }
    }

    private static byte[] wrapPcmAsWav(byte[] pcmData, int sampleRate, int channels, int bitsPerSample) {
        int byteRate = sampleRate * channels * bitsPerSample / 8;
        int blockAlign = channels * bitsPerSample / 8;
        int dataSize = pcmData.length;
        int chunkSize = 36 + dataSize;

        ByteBuffer header = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN);
        header.put("RIFF".getBytes(StandardCharsets.US_ASCII));
        header.putInt(chunkSize);
        header.put("WAVE".getBytes(StandardCharsets.US_ASCII));
        header.put("fmt ".getBytes(StandardCharsets.US_ASCII));
        header.putInt(16);
        header.putShort((short) 1); // PCM
        header.putShort((short) channels);
        header.putInt(sampleRate);
        header.putInt(byteRate);
        header.putShort((short) blockAlign);
        header.putShort((short) bitsPerSample);
        header.put("data".getBytes(StandardCharsets.US_ASCII));
        header.putInt(dataSize);

        byte[] wav = new byte[44 + dataSize];
        System.arraycopy(header.array(), 0, wav, 0, 44);
        System.arraycopy(pcmData, 0, wav, 44, dataSize);
        return wav;
    }

    private static String extractTextFromGeminiResponse(String json) {
        Matcher m = Pattern.compile("\"text\"\\s*:\\s*\"((?:[^\"\\\\]|\\\\.)*)\"").matcher(json);
        if (m.find()) {
            return m.group(1)
                    .replace("\\n", "\n")
                    .replace("\\r", "")
                    .replace("\\\"", "\"")
                    .replace("\\\\", "\\");
        }
        return "";
    }

    private static String escapeJson(String text) {
        return text.replace("\\", "\\\\")
                   .replace("\"", "\\\"")
                   .replace("\n", "\\n")
                   .replace("\r", "\\r");
    }

    public static void main(String[] args) throws Exception {
        List<Mixer.Info> devices = AudioCapture.listSupportedInputDevices();
        System.out.println("=== 可用音訊輸入裝置 ===");
        for (int i = 0; i < devices.size(); i++) {
            System.out.printf("[%d] %s%n", i, devices.get(i).getName());
        }
        System.out.println("========================");

        Integer deviceIndex = (args.length > 0) ? Integer.valueOf(args[0]) : null;
        if (deviceIndex == null) {
            for (int i = 0; i < devices.size(); i++) {
                if (devices.get(i).getName().toLowerCase().contains("cable output")) {
                    deviceIndex = i;
                    System.out.println("自動偵測並選用虛擬音源線: [" + i + "] " + devices.get(i).getName());
                    break;
                }
            }
        }

        SubtitlePublisher publisher = new SubtitlePublisher(Paths.get("windows-client", "live-sub.json"));
        LivePipeline pipeline = new LivePipeline(publisher, "zh-TW");
        AudioCapture capture = new AudioCapture();

        Runtime.getRuntime().addShutdownHook(new Thread(() -> {
            capture.stop();
            System.out.println("\n已停止即時字幕管線。");
        }));

        capture.start(deviceIndex, pipeline::onAudioChunk);
        System.out.println("即時字幕管線運作中（按 Ctrl + C 結束）...");
        Thread.currentThread().join();
    }
}