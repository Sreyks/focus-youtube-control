package com.focus.guard

import android.content.Context
import android.util.Log
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/**
 * Общение с сервером на компьютере. Модель — суточный бюджет минут:
 * пока он не кончился, шортсы смотреть можно; сервер сам решает,
 * заблокировано сейчас или нет, на основе того, сколько секунд уже
 * "натикало". Телефон только читает статус и шлёт тики за реальный
 * просмотр — изменить бюджет можно только с компьютера, паролем,
 * которого в этом приложении нет.
 */
data class FocusStatus(val blocked: Boolean, val remainingSeconds: Int, val budgetMinutes: Int)

object ScheduleClient {
    private const val TAG = "FocusSchedule"

    fun fetchStatus(context: Context): FocusStatus? {
        val base = ScheduleStore.getServerUrl(context)
        return try {
            val url = URL("$base/api/status")
            val conn = url.openConnection() as HttpURLConnection
            conn.connectTimeout = 4000
            conn.readTimeout = 4000
            conn.requestMethod = "GET"
            val code = conn.responseCode
            if (code != 200) {
                Log.w(TAG, "Сервер ответил кодом $code")
                return null
            }
            val body = conn.inputStream.bufferedReader().use { it.readText() }
            parseAndCache(context, body)
        } catch (e: Exception) {
            Log.w(TAG, "Не удалось достучаться до сервера: ${e.message}")
            null
        }
    }

    /** Сообщает серверу, что видели шортс ещё [seconds] секунд, и списывает их с бюджета. */
    fun sendTick(context: Context, seconds: Int): FocusStatus? {
        val base = ScheduleStore.getServerUrl(context)
        return try {
            val url = URL("$base/api/tick")
            val conn = url.openConnection() as HttpURLConnection
            conn.connectTimeout = 4000
            conn.readTimeout = 4000
            conn.requestMethod = "POST"
            conn.doOutput = true
            conn.setRequestProperty("Content-Type", "application/json")
            conn.outputStream.use { it.write("""{"seconds":$seconds}""".toByteArray()) }
            val code = conn.responseCode
            if (code != 200) {
                Log.w(TAG, "Тик: сервер ответил кодом $code")
                return null
            }
            val body = conn.inputStream.bufferedReader().use { it.readText() }
            parseAndCache(context, body)
        } catch (e: Exception) {
            Log.w(TAG, "Не удалось отправить тик: ${e.message}")
            null
        }
    }

    private fun parseAndCache(context: Context, body: String): FocusStatus {
        val json = JSONObject(body)
        val status = FocusStatus(
            blocked = json.getBoolean("shorts_blocked"),
            remainingSeconds = json.optInt("remaining_seconds", 0),
            budgetMinutes = json.optInt("budget_minutes", 0)
        )
        ScheduleStore.setCachedShortsBlocked(context, status.blocked)
        ScheduleStore.setCachedRemainingSeconds(context, status.remainingSeconds)
        return status
    }
}
