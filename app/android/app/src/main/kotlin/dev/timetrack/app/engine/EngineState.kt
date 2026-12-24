package dev.timetrack.app.engine

import android.content.Context
import android.content.SharedPreferences

/** What the engine remembers between runs. Timestamps are epoch ms. */
interface EngineState {
    var lastCollectedMs: Long?
    var nextSeq: Int
    /** False until the next seq has been checked against the relay after pairing (S3). */
    var seqChecked: Boolean
    var lastAckSeq: Int
    /** Highest seq the relay confirmed storing; unacked seqs above it are PUT again. */
    var lastPutSeq: Int
    var lastAckMs: Long?
    var lastUploadMs: Long?
    /** Set when a round reached the relay without error, even with nothing to upload. */
    var lastSyncOkMs: Long?
    var snapshotEtag: String?
    /** The snapshot's generated_at. */
    var snapshotMs: Long?
    var lastError: String?
    var pairedSinceMs: Long?
    /** yyyy-mm-dd of the last stale-sync notification. */
    var lastStaleNotifyDay: String?
    /** Logical day (yyyy-mm-dd) of the last distracting-line notification. */
    var lastLimitNotifyDay: String?
}

class MemoryEngineState : EngineState {
    override var lastCollectedMs: Long? = null
    override var nextSeq = 1
    override var seqChecked = false
    override var lastAckSeq = 0
    override var lastPutSeq = 0
    override var lastAckMs: Long? = null
    override var lastUploadMs: Long? = null
    override var lastSyncOkMs: Long? = null
    override var snapshotEtag: String? = null
    override var snapshotMs: Long? = null
    override var lastError: String? = null
    override var pairedSinceMs: Long? = null
    override var lastStaleNotifyDay: String? = null
    override var lastLimitNotifyDay: String? = null
}

/** SharedPreferences-backed state; every write is committed before returning. */
class PrefsEngineState(ctx: Context) : EngineState {
    private val p: SharedPreferences = ctx.getSharedPreferences("engine", Context.MODE_PRIVATE)

    private fun long(k: String): Long? = if (p.contains(k)) p.getLong(k, 0) else null
    private fun setLong(k: String, v: Long?) {
        p.edit().apply { if (v == null) remove(k) else putLong(k, v) }.commit()
    }
    private fun setString(k: String, v: String?) {
        p.edit().apply { if (v == null) remove(k) else putString(k, v) }.commit()
    }

    override var lastCollectedMs: Long?
        get() = long("lastCollectedMs")
        set(v) = setLong("lastCollectedMs", v)
    override var nextSeq: Int
        get() = p.getInt("nextSeq", 1)
        set(v) {
            p.edit().putInt("nextSeq", v).commit()
        }
    override var seqChecked: Boolean
        get() = p.getBoolean("seqChecked", false)
        set(v) {
            p.edit().putBoolean("seqChecked", v).commit()
        }
    override var lastAckSeq: Int
        get() = p.getInt("lastAckSeq", 0)
        set(v) {
            p.edit().putInt("lastAckSeq", v).commit()
        }
    override var lastPutSeq: Int
        get() = p.getInt("lastPutSeq", 0)
        set(v) {
            p.edit().putInt("lastPutSeq", v).commit()
        }
    override var lastAckMs: Long?
        get() = long("lastAckMs")
        set(v) = setLong("lastAckMs", v)
    override var lastUploadMs: Long?
        get() = long("lastUploadMs")
        set(v) = setLong("lastUploadMs", v)
    override var lastSyncOkMs: Long?
        get() = long("lastSyncOkMs")
        set(v) = setLong("lastSyncOkMs", v)
    override var snapshotEtag: String?
        get() = p.getString("snapshotEtag", null)
        set(v) = setString("snapshotEtag", v)
    override var snapshotMs: Long?
        get() = long("snapshotMs")
        set(v) = setLong("snapshotMs", v)
    override var lastError: String?
        get() = p.getString("lastError", null)
        set(v) = setString("lastError", v)
    override var pairedSinceMs: Long?
        get() = long("pairedSinceMs")
        set(v) = setLong("pairedSinceMs", v)
    override var lastStaleNotifyDay: String?
        get() = p.getString("lastStaleNotifyDay", null)
        set(v) = setString("lastStaleNotifyDay", v)
    override var lastLimitNotifyDay: String?
        get() = p.getString("lastLimitNotifyDay", null)
        set(v) = setString("lastLimitNotifyDay", v)
}
