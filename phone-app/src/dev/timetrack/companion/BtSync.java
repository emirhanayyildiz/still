package dev.timetrack.companion;

import android.Manifest;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothDevice;
import android.bluetooth.BluetoothManager;
import android.bluetooth.BluetoothSocket;
import android.content.Context;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.os.Build;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.BufferedOutputStream;
import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.text.DateFormat;
import java.util.Date;
import java.util.UUID;

/** Sends the buffer to the laptop's timetrack Bluetooth receiver. */
final class BtSync {
    // Must match SERVICE_UUID in src/timetrack/phone/bt_receiver.py
    static final UUID SERVICE = UUID.fromString("6f1c2c5e-4b8e-4e7a-9a51-7d1f3b2a7c10");
    private static final String[] TRACKED = {
        "com.instagram.android", "com.reddit.frontpage", "com.twitter.android",
        "com.snapchat.android", "com.zhiliaoapp.musically", "com.facebook.katana",
    };

    private BtSync() {}

    static boolean hasPermission(Context ctx) {
        return Build.VERSION.SDK_INT < 31
            || ctx.checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT) == PackageManager.PERMISSION_GRANTED;
    }

    /** Returns a one-line human status; never throws. */
    static String sync(Context ctx, Store store) {
        String status;
        try {
            status = trySync(ctx, store);
        } catch (IOException e) {
            status = "Laptop not reachable (" + e.getMessage() + ")";
        } catch (JSONException | RuntimeException e) {
            status = "Sync error: " + e;
        }
        String stamped = DateFormat.getTimeInstance(DateFormat.SHORT).format(new Date()) + " · " + status;
        store.setStatus(stamped);
        return stamped;
    }

    private static String trySync(Context ctx, Store store) throws IOException, JSONException {
        if (store.laptop().isEmpty() || store.token().isEmpty()) return "Pick the laptop and enter the code first";
        if (!hasPermission(ctx)) return "Bluetooth permission needed";
        BluetoothAdapter adapter = ctx.getSystemService(BluetoothManager.class).getAdapter();
        if (adapter == null || !adapter.isEnabled()) return "Bluetooth is off; will retry";
        BluetoothDevice laptop = adapter.getRemoteDevice(store.laptop());
        try (BluetoothSocket sock = laptop.createRfcommSocketToServiceRecord(SERVICE)) {
            sock.connect();
            OutputStream out = new BufferedOutputStream(sock.getOutputStream(), 16384);
            JSONObject head = new JSONObject();
            head.put("v", 1);
            head.put("token", store.token());
            head.put("device", Build.MODEL);
            head.put("now", System.currentTimeMillis());
            head.put("installed", installed(ctx));
            out.write((head.toString() + "\n").getBytes(StandardCharsets.UTF_8));
            store.copyTo(out);
            out.write("END\n".getBytes(StandardCharsets.UTF_8));
            out.flush();
            BufferedReader in = new BufferedReader(new InputStreamReader(sock.getInputStream(), StandardCharsets.UTF_8));
            String line = in.readLine();
            if (line == null) return "Laptop closed the connection";
            JSONObject reply = new JSONObject(line);
            if (!reply.optBoolean("ok")) return "Laptop refused: " + reply.optString("error");
            store.prune(reply.getLong("keep_from"));
            return "Synced " + reply.optInt("events") + " events (" + reply.optInt("new") + " new sessions)";
        }
    }

    private static JSONObject installed(Context ctx) throws JSONException {
        JSONObject o = new JSONObject();
        PackageManager pm = ctx.getPackageManager();
        for (String pkg : TRACKED) {
            try {
                PackageInfo info = pm.getPackageInfo(pkg, 0);
                o.put(pkg, info.firstInstallTime);
            } catch (PackageManager.NameNotFoundException e) {
                o.put(pkg, JSONObject.NULL);
            }
        }
        return o;
    }
}
