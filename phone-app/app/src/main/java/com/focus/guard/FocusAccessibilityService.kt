package com.focus.guard

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.graphics.Color
import android.graphics.Path
import android.graphics.PixelFormat
import android.graphics.Rect
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.view.Gravity
import android.view.WindowManager
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.widget.TextView
import android.widget.Toast

/**
 * Служба слежения. Включается вручную в системных настройках Accessibility.
 *
 * Модель — суточный бюджет минут (не просто вкл/выкл):
 * 1. Раз в 30 секунд в фоне спрашиваем у сервера статус (на случай, если
 *    бюджет обнулили/добавили с компьютера, пока шортсы не открыты).
 * 2. При каждом изменении экрана внутри YouTube смотрим дерево экрана и ищем
 *    признаки, что сейчас открыты именно шортсы (а не обычное видео).
 * 3. Пока открыт шортс и бюджет ещё не кончился — раз в TICK_INTERVAL_MS
 *    шлём серверу "тик" (сколько секунд посмотрели), сервер списывает их
 *    с бюджета и сразу говорит, не кончился ли он. Поверх экрана в это
 *    время висит маленький таймер с обратным отсчётом (просто число,
 *    без названия приложения).
 * 4. Как только бюджет кончился — уходим на вкладку Home (тем же способом,
 *    каким это сделал бы пользователь пальцем).
 *
 * Признаки шортсов подобраны и проверены вживую на настоящем YouTube
 * (см. detectShortsScreen). Если YouTube обновится и признаки перестанут
 * работать — включите DEBUG_DUMP ниже и смотрите Logcat по тегу
 * "FocusDebug", там будет дерево экрана с текстами всех элементов.
 */
class FocusAccessibilityService : AccessibilityService() {

    companion object {
        private const val TAG = "FocusService"
        private const val DEBUG_TAG = "FocusDebug"
        private const val YOUTUBE_PACKAGE = "com.google.android.youtube"
        private const val POLL_INTERVAL_MS = 30_000L
        private const val EVENT_THROTTLE_MS = 400L

        // После того как мы сами ткнули на Home, экран ещё какое-то время
        // перестраивается и шлёт события. Если реагировать на них тоже,
        // новый жест обрывает предыдущий (у системы в моменте только один
        // активный жест) и переход на Home не успевает случиться.
        private const val ACTION_COOLDOWN_MS = 1500L

        // Как часто списываем секунды с суточного бюджета, пока открыт шортс.
        private const val TICK_INTERVAL_MS = 15_000L

        // Как часто обновляется цифра на таймере поверх экрана.
        private const val OVERLAY_UPDATE_MS = 1_000L

        // Если событие "мы на шортсе" было позже этого времени назад —
        // считаем, что шортс всё ещё открыт (события летят при любом
        // изменении на экране, минимум раз в несколько секунд).
        private const val SHORTS_FRESHNESS_MS = 6_000L

        // Отладочный дамп дерева экрана в Logcat — выключен, признаки уже
        // подобраны и проверены на реальном YouTube (21.09.2026).
        private const val DEBUG_DUMP = false
    }

    private val handler = Handler(Looper.getMainLooper())
    private var shortsBlocked: Boolean = true
    private var lastEventProcessedAt = 0L
    private var lastActionAt = 0L
    private var lastSeenShortsAt = 0L
    private var localRemainingSeconds = 0

    private val windowManager by lazy { getSystemService(WINDOW_SERVICE) as WindowManager }
    private var overlayView: TextView? = null

    private val pollRunnable = object : Runnable {
        override fun run() {
            Thread {
                val status = ScheduleClient.fetchStatus(applicationContext)
                if (status != null) {
                    shortsBlocked = status.blocked
                    localRemainingSeconds = status.remainingSeconds
                    Log.d(TAG, "Статус с сервера: blocked=${status.blocked}, осталось=${status.remainingSeconds}с")
                }
            }.start()
            handler.postDelayed(this, POLL_INTERVAL_MS)
        }
    }

    private val tickRunnable = object : Runnable {
        override fun run() {
            val now = System.currentTimeMillis()
            val stillOnShorts = now - lastSeenShortsAt <= SHORTS_FRESHNESS_MS
            if (stillOnShorts && !shortsBlocked) {
                Thread {
                    val status = ScheduleClient.sendTick(applicationContext, (TICK_INTERVAL_MS / 1000).toInt())
                    if (status != null) {
                        shortsBlocked = status.blocked
                        localRemainingSeconds = status.remainingSeconds
                        Log.d(TAG, "Тик отправлен, осталось=${status.remainingSeconds}с")
                        if (status.blocked) {
                            handler.post { tryLeaveShortsNow() }
                        }
                    }
                }.start()
            }
            handler.postDelayed(this, TICK_INTERVAL_MS)
        }
    }

    /** Раз в секунду: рисует/прячет таймер и тикает его вниз локально между ответами сервера. */
    private val uiRunnable = object : Runnable {
        override fun run() {
            val now = System.currentTimeMillis()
            val stillOnShorts = now - lastSeenShortsAt <= SHORTS_FRESHNESS_MS
            if (stillOnShorts && !shortsBlocked) {
                if (localRemainingSeconds > 0) localRemainingSeconds--
                showOverlay()
                overlayView?.text = formatTime(localRemainingSeconds)
            } else {
                hideOverlay()
            }
            handler.postDelayed(this, OVERLAY_UPDATE_MS)
        }
    }

    override fun onServiceConnected() {
        super.onServiceConnected()
        shortsBlocked = ScheduleStore.getCachedShortsBlocked(applicationContext)
        localRemainingSeconds = ScheduleStore.getCachedRemainingSeconds(applicationContext)
        handler.post(pollRunnable)
        handler.postDelayed(tickRunnable, TICK_INTERVAL_MS)
        handler.post(uiRunnable)
        Log.i(TAG, "Служба запущена")
    }

    /** Бюджет только что кончился (пришло по тику) — пробуем уйти с шортса прямо сейчас. */
    private fun tryLeaveShortsNow() {
        val now = System.currentTimeMillis()
        if (now - lastActionAt < ACTION_COOLDOWN_MS) return
        val root = rootInActiveWindow ?: return
        if (detectShortsScreen(root)) {
            leaveShorts(root, now)
        }
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        event ?: return
        if (event.packageName?.toString() != YOUTUBE_PACKAGE) return

        val now = System.currentTimeMillis()
        if (now - lastEventProcessedAt < EVENT_THROTTLE_MS) return
        lastEventProcessedAt = now

        if (now - lastActionAt < ACTION_COOLDOWN_MS) return

        val root = rootInActiveWindow ?: return

        if (DEBUG_DUMP) {
            Log.d(DEBUG_TAG, "---- dump start ----")
            dumpTree(root, 0)
            Log.d(DEBUG_TAG, "---- dump end ----")
        }

        if (detectShortsScreen(root)) {
            lastSeenShortsAt = now
            if (shortsBlocked) {
                leaveShorts(root, now)
            }
        }
    }

    private fun leaveShorts(root: AccessibilityNodeInfo, now: Long) {
        // "Назад" не помогает: если зайти в шортсы через нижнюю вкладку,
        // это же и есть "дно" стека — назад просто листает следующий
        // шортс. Поэтому имитируем настоящее касание по вкладке Home —
        // так же, как это сделал бы пальцем человек.
        lastActionAt = now
        hideOverlay()
        val tapped = tapNodeByText(root, "Home")
        Log.i(TAG, "Бюджет исчерпан — тап по Home: $tapped")
        if (!tapped) {
            performGlobalAction(GLOBAL_ACTION_BACK)
        }
        handler.post {
            Toast.makeText(applicationContext, "Бюджет времени на шортсы закончился", Toast.LENGTH_SHORT).show()
        }
    }

    // ---- Таймер поверх экрана ----

    private fun ensureOverlayView(): TextView {
        overlayView?.let { return it }

        val view = TextView(this).apply {
            setTextColor(Color.WHITE)
            textSize = 14f
            setPadding(20, 10, 20, 10)
            setBackgroundColor(Color.argb(160, 0, 0, 0))
        }

        val type = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
        } else {
            @Suppress("DEPRECATION")
            WindowManager.LayoutParams.TYPE_PHONE
        }

        val params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            type,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE or
                WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = 24
            y = 60
        }

        try {
            windowManager.addView(view, params)
            overlayView = view
        } catch (e: Exception) {
            // Нет разрешения "поверх других приложений" — просто без таймера,
            // блокировка при этом всё равно работает.
            Log.w(TAG, "Не удалось показать таймер: ${e.message}")
        }
        return view
    }

    private fun showOverlay() {
        if (overlayView == null) ensureOverlayView()
    }

    private fun hideOverlay() {
        val view = overlayView ?: return
        try {
            windowManager.removeView(view)
        } catch (e: Exception) {
            // уже убрано системой — ничего страшного
        }
        overlayView = null
    }

    private fun formatTime(totalSeconds: Int): String {
        val safe = totalSeconds.coerceAtLeast(0)
        val minutes = safe / 60
        val seconds = safe % 60
        return String.format("%d:%02d", minutes, seconds)
    }

    // ---- Поиск и тап по вкладке ----

    private fun tapNodeByText(root: AccessibilityNodeInfo, text: String): Boolean {
        val matches = root.findAccessibilityNodeInfosByText(text) ?: return false
        Log.d(TAG, "tapNodeByText('$text'): найдено совпадений ${matches.size}")
        for (match in matches) {
            if (tapNodeCenter(match)) return true
        }
        return false
    }

    private fun tapNodeCenter(node: AccessibilityNodeInfo): Boolean {
        val rect = Rect()
        node.getBoundsInScreen(rect)
        Log.d(TAG, "tapNodeCenter: bounds=$rect class=${node.className} clickable=${node.isClickable}")
        if (rect.width() <= 0 || rect.height() <= 0) return false

        val path = Path()
        path.moveTo(rect.centerX().toFloat(), rect.centerY().toFloat())
        val gesture = GestureDescription.Builder()
            .addStroke(GestureDescription.StrokeDescription(path, 0, 60))
            .build()
        val dispatched = dispatchGesture(gesture, object : AccessibilityService.GestureResultCallback() {
            override fun onCompleted(gestureDescription: GestureDescription?) {
                Log.d(TAG, "Жест выполнен (onCompleted)")
            }
            override fun onCancelled(gestureDescription: GestureDescription?) {
                Log.w(TAG, "Жест отменён (onCancelled)")
            }
        }, null)
        Log.d(TAG, "dispatchGesture вернул: $dispatched")
        return dispatched
    }

    /**
     * YouTube не отдаёт resource-id и понятные имена классов через
     * Accessibility (проверено вживую 21.09.2026) — поэтому определяем
     * шортсы по текстам на экране, а не по id.
     *
     * Когда открыт шортс, в том же дереве экрана одновременно видны:
     * кнопка "Subscribe" (на канал шортса) и нижние вкладки "Home" и
     * "Shorts" (они остаются в дереве, потому что шортс открывается
     * поверх главного экрана с вкладками).
     *
     * На обычном видео (watch-странице) нижних вкладок в дереве вообще
     * нет — там отдельный экран без них, зато есть блок "Comments".
     * Поэтому обычное видео так не спутать с шортсом.
     */
    private fun detectShortsScreen(root: AccessibilityNodeInfo): Boolean {
        val texts = HashSet<String>()
        collectTexts(root, texts, 0)

        val hasHomeTab = texts.any { it.equals("Home", ignoreCase = true) }
        val hasShortsTab = texts.any { it.equals("Shorts", ignoreCase = true) }
        val hasSubscribe = texts.any {
            it.equals("Subscribe", ignoreCase = true) || it.equals("Subscribed", ignoreCase = true)
        }

        return hasHomeTab && hasShortsTab && hasSubscribe
    }

    private fun collectTexts(node: AccessibilityNodeInfo, out: MutableSet<String>, depth: Int) {
        if (depth > 30) return
        node.text?.toString()?.trim()?.let { if (it.isNotEmpty()) out.add(it) }
        for (i in 0 until node.childCount) {
            val child = node.getChild(i) ?: continue
            collectTexts(child, out, depth + 1)
        }
    }

    private fun dumpTree(node: AccessibilityNodeInfo, depth: Int) {
        if (depth > 15) return
        val indent = "  ".repeat(depth)
        val id = node.viewIdResourceName
        val cls = node.className
        val text = node.text
        Log.d(DEBUG_TAG, "$indent id=$id class=$cls text=$text")
        for (i in 0 until node.childCount) {
            val child = node.getChild(i) ?: continue
            dumpTree(child, depth + 1)
        }
    }

    override fun onInterrupt() {
        Log.w(TAG, "Служба прервана системой")
    }

    override fun onDestroy() {
        super.onDestroy()
        handler.removeCallbacks(pollRunnable)
        handler.removeCallbacks(tickRunnable)
        handler.removeCallbacks(uiRunnable)
        hideOverlay()
    }
}
