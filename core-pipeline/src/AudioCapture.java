import javax.sound.sampled.*;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.ArrayList;
import java.util.List;

public class AudioCapture {

    // 依照 docs/protocol.md 第 1 節定義的音訊規格
    public static final float SAMPLE_RATE = 16000.0f;
    public static final int SAMPLE_SIZE_BITS = 16;
    public static final int CHANNELS = 1;
    public static final boolean SIGNED = true;
    public static final boolean BIG_ENDIAN = false; // PCM_S16LE
    public static final int CHUNK_MS = 40;          // 每 40ms 一個封包 (640 samples = 1280 bytes)

    @FunctionalInterface
    public interface AudioChunkListener {
        void onAudioChunk(byte[] pcmData, int length, double rmsLevel);
    }

    private final AudioFormat format;
    private final int chunkBytes;
    private TargetDataLine line;
    private volatile boolean running = false;

    public AudioCapture() {
        this.format = new AudioFormat(SAMPLE_RATE, SAMPLE_SIZE_BITS, CHANNELS, SIGNED, BIG_ENDIAN);
        int samplesPerChunk = (int) (SAMPLE_RATE * CHUNK_MS / 1000.0f);
        this.chunkBytes = samplesPerChunk * (SAMPLE_SIZE_BITS / 8) * CHANNELS; // 1280 bytes
    }

    public static List<Mixer.Info> listSupportedInputDevices() {
        AudioFormat targetFormat = new AudioFormat(SAMPLE_RATE, SAMPLE_SIZE_BITS, CHANNELS, SIGNED, BIG_ENDIAN);
        DataLine.Info info = new DataLine.Info(TargetDataLine.class, targetFormat);
        List<Mixer.Info> supported = new ArrayList<>();

        for (Mixer.Info mixerInfo : AudioSystem.getMixerInfo()) {
            Mixer mixer = AudioSystem.getMixer(mixerInfo);
            if (mixer.isLineSupported(info)) {
                supported.add(mixerInfo);
            }
        }
        return supported;
    }

    public void start(Integer deviceIndex, AudioChunkListener listener) throws LineUnavailableException {
        DataLine.Info info = new DataLine.Info(TargetDataLine.class, format);
        List<Mixer.Info> devices = listSupportedInputDevices();

        if (deviceIndex != null && deviceIndex >= 0 && deviceIndex < devices.size()) {
            Mixer mixer = AudioSystem.getMixer(devices.get(deviceIndex));
            line = (TargetDataLine) mixer.getLine(info);
            System.out.println("使用指定音訊裝置: " + devices.get(deviceIndex).getName());
        } else {
            if (!AudioSystem.isLineSupported(info)) {
                throw new LineUnavailableException("系統找不到支援 16kHz 單聲道 16-bit PCM 的錄音裝置");
            }
            line = (TargetDataLine) AudioSystem.getLine(info);
            System.out.println("使用系統預設錄音裝置");
        }

        // 緩衝區設為 4 個封包大小，兼顧低延遲與防掉幀
        line.open(format, chunkBytes * 4);
        line.start();
        running = true;

        Thread captureThread = new Thread(() -> {
            byte[] buffer = new byte[chunkBytes];
            while (running) {
                int bytesRead = line.read(buffer, 0, buffer.length);
                if (bytesRead > 0 && listener != null) {
                    double rms = calculateRms(buffer, bytesRead);
                    byte[] packet = new byte[bytesRead];
                    System.arraycopy(buffer, 0, packet, 0, bytesRead);
                    listener.onAudioChunk(packet, bytesRead, rms);
                }
            }
        }, "pcm-audio-capture");
        captureThread.setDaemon(true);
        captureThread.start();
    }

    public void stop() {
        running = false;
        if (line != null) {
            line.stop();
            line.close();
        }
    }

    // 計算 16-bit Little-Endian PCM 的均方根音量 (0.0 ~ 1.0)
    public static double calculateRms(byte[] pcmData, int length) {
        int sampleCount = length / 2;
        if (sampleCount == 0) return 0.0;

        ByteBuffer bb = ByteBuffer.wrap(pcmData, 0, length).order(ByteOrder.LITTLE_ENDIAN);
        double sumSquares = 0.0;
        for (int i = 0; i < sampleCount; i++) {
            short sample = bb.getShort();
            double normalized = sample / 32768.0;
            sumSquares += normalized * normalized;
        }
        return Math.sqrt(sumSquares / sampleCount);
    }

    private static String renderVolumeBar(double rms) {
        // 放大顯示靈敏度，方便觀察一般說話音量
        int bars = (int) Math.min(30, Math.round(rms * 150));
        StringBuilder sb = new StringBuilder("[");
        for (int i = 0; i < 30; i++) {
            sb.append(i < bars ? "#" : "-");
        }
        sb.append("]");
        return sb.toString();
    }

    public static void main(String[] args) throws Exception {
        List<Mixer.Info> devices = listSupportedInputDevices();
        System.out.println("=== 可用的 16kHz PCM 輸入裝置 ===");
        for (int i = 0; i < devices.size(); i++) {
            System.out.printf("[%d] %s (%s)%n", i, devices.get(i).getName(), devices.get(i).getDescription());
        }
        System.out.println("=================================");

        Integer selectedIndex = (args.length > 0) ? Integer.valueOf(args[0]) : null;
        AudioCapture capture = new AudioCapture();

        System.out.println("開始擷取 16kHz 單聲道 PCM 音訊（測試 15 秒，請對麥克風說話或播放聲音）...");
        capture.start(selectedIndex, (pcmData, length, rms) -> {
            double db = (rms > 1e-6) ? 20.0 * Math.log10(rms) : -90.0;
            System.out.printf("\r封包: %4d Bytes | 音量: %s %6.1f dBFS", length, renderVolumeBar(rms), db);
        });

        Thread.sleep(15000);
        capture.stop();
        System.out.println("\n音訊擷取測試結束。");
    }
}
