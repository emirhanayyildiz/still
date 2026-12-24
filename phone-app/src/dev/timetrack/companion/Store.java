package dev.timetrack.companion;

import android.content.Context;
import android.content.SharedPreferences;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.OutputStreamWriter;
import java.io.Writer;
import java.nio.charset.StandardCharsets;

/** Settings plus the on-phone event buffer (kept until the laptop confirms it). */
final class Store {
    private static final String FILE = "events.txt";
    private final Context ctx;
    private final SharedPreferences prefs;

    Store(Context ctx) {
        this.ctx = ctx.getApplicationContext();
        this.prefs = this.ctx.getSharedPreferences("timetrack", Context.MODE_PRIVATE);
    }

    String laptop() { return prefs.getString("laptop", ""); }
    String token() { return prefs.getString("token", ""); }
    long lastCollected() { return prefs.getLong("last_collected", 0); }
    String status() { return prefs.getString("status", "Not synced yet"); }

    void setLaptop(String mac, String token) {
        prefs.edit().putString("laptop", mac).putString("token", token.trim().toUpperCase()).apply();
    }

    void setLastCollected(long t) { prefs.edit().putLong("last_collected", t).apply(); }
    void setStatus(String s) { prefs.edit().putString("status", s).apply(); }

    File buffer() { return new File(ctx.getFilesDir(), FILE); }

    synchronized void append(String lines) throws IOException {
        if (lines.isEmpty()) return;
        try (Writer w = new OutputStreamWriter(new FileOutputStream(buffer(), true), StandardCharsets.UTF_8)) {
            w.write(lines);
        }
    }

    synchronized long bufferedLines() {
        long n = 0;
        try (BufferedReader r = reader()) {
            while (r.readLine() != null) n++;
        } catch (IOException e) {
            return 0;
        }
        return n;
    }

    synchronized void copyTo(OutputStream out) throws IOException {
        File f = buffer();
        if (!f.exists()) return;
        byte[] buf = new byte[16384];
        try (FileInputStream in = new FileInputStream(f)) {
            int n;
            while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
        }
    }

    /** Drop events the laptop has stored (everything before keepFrom ms). */
    synchronized void prune(long keepFrom) throws IOException {
        File f = buffer();
        if (!f.exists()) return;
        File tmp = new File(ctx.getFilesDir(), FILE + ".tmp");
        try (BufferedReader r = reader();
             Writer w = new OutputStreamWriter(new FileOutputStream(tmp), StandardCharsets.UTF_8)) {
            String line;
            while ((line = r.readLine()) != null) {
                if (timeOf(line) >= keepFrom) w.write(line + "\n");
            }
        }
        if (!tmp.renameTo(f)) throw new IOException("could not replace buffer");
    }

    private BufferedReader reader() throws IOException {
        File f = buffer();
        if (!f.exists()) f.createNewFile();
        return new BufferedReader(new InputStreamReader(new FileInputStream(f), StandardCharsets.UTF_8));
    }

    static long timeOf(String line) {
        int sp = line.indexOf(' ');
        try {
            return Long.parseLong(line.substring(5, sp < 0 ? line.length() : sp));
        } catch (RuntimeException e) {
            return Long.MAX_VALUE;   // keep anything unparseable rather than lose it
        }
    }
}
