package dev.timetrack.app

import android.content.Intent
import android.os.Bundle
import dev.timetrack.app.engine.EngineChannel
import dev.timetrack.app.engine.Schedule
import dev.timetrack.app.engine.SharedText
import dev.timetrack.app.focus.GreyHours
import dev.timetrack.app.focus.Sessions
import dev.timetrack.app.focus.WatchService
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine

class MainActivity : FlutterActivity() {
    private var channel: EngineChannel? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Schedule.ensure(this)
        GreyHours.reconcile(this)
        Sessions.reconcile(this)
        WatchService.sync(this)
        SharedText.offer(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        SharedText.offer(intent)
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        channel = EngineChannel(this, flutterEngine.dartExecutor.binaryMessenger)
    }

    override fun cleanUpFlutterEngine(flutterEngine: FlutterEngine) {
        channel?.dispose()
        channel = null
        super.cleanUpFlutterEngine(flutterEngine)
    }
}
