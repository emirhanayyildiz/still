package dev.timetrack.companion;

import android.Manifest;
import android.app.Activity;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothDevice;
import android.bluetooth.BluetoothManager;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.List;

/** One screen: grant access, pick the laptop, enter the code, sync. */
public final class MainActivity extends Activity {
    private static final int BG = Color.parseColor("#0d0d0d");
    private static final int SURFACE = Color.parseColor("#1a1a19");
    private static final int INK = Color.parseColor("#f0efec");
    private static final int INK2 = Color.parseColor("#c3c2b7");
    private static final int ACCENT = Color.parseColor("#3987e5");

    private Store store;
    private TextView status, accessState, btState;
    private Spinner laptops;
    private EditText code;
    private final List<String> macs = new ArrayList<>();

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        store = new Store(this);
        SyncJob.schedule(this);

        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        int pad = dp(20);
        col.setPadding(pad, pad * 2, pad, pad);
        col.setBackgroundColor(BG);

        col.addView(text("timetrack", 28, INK, true));
        col.addView(text("Sends your phone usage to your laptop over Bluetooth. Nothing goes to the internet "
            + "(the app has no internet permission).", 14, INK2, false));

        col.addView(section("1 · Usage access"));
        accessState = text("", 14, INK2, false);
        col.addView(accessState);
        col.addView(button("Open Usage access settings", v ->
            startActivity(new Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS))));

        col.addView(section("2 · Bluetooth"));
        btState = text("", 14, INK2, false);
        col.addView(btState);
        col.addView(button("Allow Bluetooth", v -> {
            if (Build.VERSION.SDK_INT >= 31) requestPermissions(new String[]{Manifest.permission.BLUETOOTH_CONNECT}, 1);
        }));
        col.addView(text("Laptop (pair it in Bluetooth settings first):", 14, INK2, false));
        laptops = new Spinner(this);
        laptops.setBackgroundColor(SURFACE);
        col.addView(laptops);

        col.addView(section("3 · Pairing code"));
        col.addView(text("On the laptop run: timetrack phone-pair", 14, INK2, false));
        code = new EditText(this);
        code.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS);
        code.setTextColor(INK);
        code.setHintTextColor(INK2);
        code.setHint("8-character code");
        code.setText(store.token());
        col.addView(code);

        col.addView(button("Save & sync now", v -> saveAndSync()));
        status = text(store.status(), 14, INK, false);
        status.setPadding(0, dp(16), 0, 0);
        col.addView(status);

        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(BG);
        scroll.addView(col);
        setContentView(scroll);
    }

    @Override
    protected void onResume() {
        super.onResume();
        refresh();
    }

    @Override
    public void onRequestPermissionsResult(int req, String[] perms, int[] results) {
        refresh();
    }

    private void refresh() {
        boolean access = Collector.hasUsageAccess(this);
        accessState.setText(access ? "✔ Granted" : "▲ Not granted: tap below, find timetrack, allow it");
        boolean bt = BtSync.hasPermission(this);
        btState.setText(bt ? "✔ Allowed" : "▲ Not allowed yet");
        macs.clear();
        List<String> names = new ArrayList<>();
        int selected = 0;
        if (bt) {
            BluetoothAdapter adapter = getSystemService(BluetoothManager.class).getAdapter();
            if (adapter != null) {
                for (BluetoothDevice d : adapter.getBondedDevices()) {
                    if (d.getAddress().equals(store.laptop())) selected = macs.size();
                    macs.add(d.getAddress());
                    names.add((d.getName() == null ? "?" : d.getName()) + "  " + d.getAddress());
                }
            }
        }
        if (names.isEmpty()) names.add("No paired devices yet");
        ArrayAdapter<String> ad = new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item, names);
        laptops.setAdapter(ad);
        laptops.setSelection(selected);
        status.setText(store.status() + "\nWaiting to send: " + store.bufferedLines() + " events");
    }

    private void saveAndSync() {
        int i = laptops.getSelectedItemPosition();
        if (i < 0 || i >= macs.size()) {
            status.setText("Pick your laptop first (pair it in Bluetooth settings).");
            return;
        }
        store.setLaptop(macs.get(i), code.getText().toString());
        status.setText("Syncing…");
        new Thread(() -> {
            String s = SyncJob.runOnce(this);
            runOnUiThread(() -> { status.setText(s); refresh(); });
        }).start();
    }

    private TextView text(String s, int sp, int color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(color);
        if (bold) t.setTypeface(Typeface.DEFAULT_BOLD);
        t.setPadding(0, dp(4), 0, dp(4));
        return t;
    }

    private TextView section(String s) {
        TextView t = text(s, 17, INK, true);
        t.setPadding(0, dp(22), 0, dp(4));
        return t;
    }

    private Button button(String label, View.OnClickListener l) {
        Button b = new Button(this);
        b.setText(label);
        b.setAllCaps(false);
        b.setTextColor(Color.WHITE);
        b.setBackgroundColor(ACCENT);
        b.setGravity(Gravity.CENTER);
        b.setOnClickListener(l);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(8);
        b.setLayoutParams(lp);
        return b;
    }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }
}
