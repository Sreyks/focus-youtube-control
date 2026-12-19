package com.focus.guard

import android.content.Context

/**
 * Локальное хранилище: адрес сервера и последний известный статус блокировки.
 * Адрес по умолчанию — 10.0.2.2, это специальный адрес, по которому эмулятор
 * видит localhost компьютера-хоста. На реальном телефоне его надо будет
 * заменить на адрес сервера в сети (см. настройку на этапе подключения устройства).
 */
object ScheduleStore {
    private const val PREFS = "focus_prefs"
    private const val KEY_SERVER_URL = "server_url"
    private const val KEY_SHORTS_BLOCKED = "shorts_blocked"
    private const val KEY_REMAINING_SECONDS = "remaining_seconds"

    private const val DEFAULT_SERVER_URL = "http://10.0.2.2:5000"

    fun getServerUrl(context: Context): String {
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        return prefs.getString(KEY_SERVER_URL, DEFAULT_SERVER_URL) ?: DEFAULT_SERVER_URL
    }

    fun setServerUrl(context: Context, url: String) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .edit().putString(KEY_SERVER_URL, url).apply()
    }

    fun getCachedShortsBlocked(context: Context): Boolean {
        // По умолчанию, пока связи с сервером ещё не было — считаем что заблокировано.
        return context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .getBoolean(KEY_SHORTS_BLOCKED, true)
    }

    fun setCachedShortsBlocked(context: Context, blocked: Boolean) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .edit().putBoolean(KEY_SHORTS_BLOCKED, blocked).apply()
    }

    fun getCachedRemainingSeconds(context: Context): Int {
        return context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .getInt(KEY_REMAINING_SECONDS, 0)
    }

    fun setCachedRemainingSeconds(context: Context, seconds: Int) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .edit().putInt(KEY_REMAINING_SECONDS, seconds).apply()
    }
}
