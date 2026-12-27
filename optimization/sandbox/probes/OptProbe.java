package optprobe;

import java.io.PrintWriter;
import java.lang.reflect.Array;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/** Temporary measuring code added to a copy of the project. Works on Java 8 and later. */
public final class OptProbe {
    private static final int COUNT = __COUNT__;
    private static final List<State> STATES = new ArrayList<State>();
    private static final List<String> DIGESTS = new ArrayList<String>();
    private static final int[] RECORDED = new int[COUNT];

    private static final class State {
        final long[] calls = new long[COUNT];
        final long[] ns = new long[COUNT];
        final int[] depth = new int[COUNT];
        int all;
        long root;
        long rootStart;
    }

    private static final ThreadLocal<State> STATE = new ThreadLocal<State>() {
        @Override protected State initialValue() {
            State s = new State();
            synchronized (STATES) { STATES.add(s); }
            return s;
        }
    };

    static {
        Runtime.getRuntime().addShutdownHook(new Thread() {
            @Override public void run() { write(); }
        });
    }

    private OptProbe() { }

    public static long enter(int id) {
        State s = STATE.get();
        s.calls[id]++;
        long start = System.nanoTime();
        if (s.all++ == 0) s.rootStart = start;
        return s.depth[id]++ == 0 ? start : Long.MIN_VALUE;
    }

    public static void exit(int id, long start) {
        long end = System.nanoTime();
        State s = STATE.get();
        s.depth[id]--;
        if (start != Long.MIN_VALUE) s.ns[id] += end - start;
        if (--s.all == 0) s.root += end - s.rootStart;
    }

    public static <T> T rec(int id, T value) {
        synchronized (DIGESTS) {
            if (RECORDED[id]++ < 3000) {
                try {
                    StringBuilder text = new StringBuilder();
                    describe(value, 0, text);
                    byte[] hash = MessageDigest.getInstance("SHA-256")
                        .digest(text.toString().getBytes(StandardCharsets.UTF_8));
                    StringBuilder hex = new StringBuilder();
                    for (int i = 0; i < 10; i++) hex.append(String.format("%02x", hash[i]));
                    DIGESTS.add(id + " " + hex);
                } catch (Exception e) {
                    DIGESTS.add(id + " unreadable");
                }
            }
        }
        return value;
    }

    private static void describe(Object v, int level, StringBuilder out) {
        if (v == null) { out.append("null"); return; }
        if (level > 5) { out.append("..."); return; }
        if (v instanceof CharSequence || v instanceof Number || v instanceof Boolean || v instanceof Character
                || v instanceof Enum) {
            out.append(v.getClass().getSimpleName()).append(':').append(v).append(';');
        } else if (v.getClass().isArray()) {
            int n = Array.getLength(v);
            out.append('[').append(n).append(':');
            for (int i = 0; i < Math.min(n, 20000); i++) describe(Array.get(v, i), level + 1, out);
            out.append(']');
        } else if (v instanceof Collection) {
            out.append('[').append(((Collection<?>) v).size()).append(':');
            for (Object o : (Collection<?>) v) describe(o, level + 1, out);
            out.append(']');
        } else if (v instanceof Map) {
            out.append('{');
            for (Map.Entry<?, ?> e : ((Map<?, ?>) v).entrySet()) {
                describe(e.getKey(), level + 1, out);
                describe(e.getValue(), level + 1, out);
            }
            out.append('}');
        } else {
            String name = v.getClass().getName();
            out.append(name.contains("$$") ? "?" : name).append(';');
        }
    }

    private static void write() {
        String dir = System.getenv("OPT_PROBE_OUT");
        if (dir == null) return;
        long root = 0;
        long[] calls = new long[COUNT];
        long[] ns = new long[COUNT];
        synchronized (STATES) {
            for (State s : STATES) {
                root += s.root;
                for (int i = 0; i < COUNT; i++) { calls[i] += s.calls[i]; ns[i] += s.ns[i]; }
            }
        }
        try (PrintWriter w = new PrintWriter(
                Files.newBufferedWriter(Paths.get(dir, UUID.randomUUID() + ".txt"), StandardCharsets.UTF_8))) {
            w.print("R " + root + "\n");
            for (int i = 0; i < COUNT; i++) if (calls[i] > 0) w.print("T " + i + " " + calls[i] + " " + ns[i] + "\n");
            synchronized (DIGESTS) { for (String d : DIGESTS) w.print("D " + d + "\n"); }
        } catch (Exception e) {
            System.err.println("optimizer probe: " + e);
        }
    }
}
