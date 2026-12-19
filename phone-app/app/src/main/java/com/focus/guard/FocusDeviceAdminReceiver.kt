package com.focus.guard

import android.app.admin.DeviceAdminReceiver
import android.content.Context
import android.content.Intent
import android.util.Log

/**
 * Регистрация приложения как администратора устройства. Пока эта роль
 * активна, Android требует сначала явно "деактивировать администратора"
 * в системных настройках, прежде чем разрешить удаление приложения —
 * это и есть защита от удаления с самого телефона.
 */
class FocusDeviceAdminReceiver : DeviceAdminReceiver() {

    override fun onEnabled(context: Context, intent: Intent) {
        Log.i("FocusAdmin", "Защита от удаления включена")
    }

    override fun onDisabled(context: Context, intent: Intent) {
        Log.i("FocusAdmin", "Защита от удаления выключена")
    }
}
