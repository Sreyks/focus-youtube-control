package com.focus.guard

import android.app.admin.DevicePolicyManager
import android.content.ComponentName
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.text.TextUtils
import androidx.appcompat.app.AppCompatActivity
import com.focus.guard.databinding.ActivityMainBinding

class MainActivity : AppCompatActivity() {

    private lateinit var binding: ActivityMainBinding

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)

        binding.enableAccessibilityButton.setOnClickListener {
            startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
        }

        binding.enableAdminButton.setOnClickListener {
            requestDeviceAdmin()
        }

        binding.checkServerButton.setOnClickListener {
            checkServer()
        }

        binding.enableOverlayButton.setOnClickListener {
            requestOverlayPermission()
        }
    }

    override fun onResume() {
        super.onResume()
        refreshStatus()
    }

    private fun refreshStatus() {
        binding.accessibilityStatus.text = if (isAccessibilityServiceEnabled()) {
            "Слежение за YouTube: включено"
        } else {
            "Слежение за YouTube: выключено"
        }

        binding.adminStatus.text = if (isDeviceAdminActive()) {
            "Защита от удаления: включена"
        } else {
            "Защита от удаления: выключена"
        }

        binding.serverStatus.text = "Связь с компьютером: не проверялась"

        binding.overlayStatus.text = if (canDrawOverlay()) {
            "Таймер поверх экрана: разрешён"
        } else {
            "Таймер поверх экрана: не разрешён"
        }
    }

    private fun canDrawOverlay(): Boolean {
        return Build.VERSION.SDK_INT < Build.VERSION_CODES.M || Settings.canDrawOverlays(this)
    }

    private fun requestOverlayPermission() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            val intent = Intent(
                Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                Uri.parse("package:$packageName")
            )
            startActivity(intent)
        }
    }

    private fun isAccessibilityServiceEnabled(): Boolean {
        val expected = "${packageName}/${FocusAccessibilityService::class.java.canonicalName}"
        val enabledServices = Settings.Secure.getString(
            contentResolver,
            Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES
        ) ?: return false
        if (TextUtils.isEmpty(enabledServices)) return false
        return enabledServices.split(":").any { it.equals(expected, ignoreCase = true) }
    }

    private fun isDeviceAdminActive(): Boolean {
        val dpm = getSystemService(DEVICE_POLICY_SERVICE) as DevicePolicyManager
        val admin = ComponentName(this, FocusDeviceAdminReceiver::class.java)
        return dpm.isAdminActive(admin)
    }

    private fun requestDeviceAdmin() {
        val admin = ComponentName(this, FocusDeviceAdminReceiver::class.java)
        val intent = Intent(DevicePolicyManager.ACTION_ADD_DEVICE_ADMIN).apply {
            putExtra(DevicePolicyManager.EXTRA_DEVICE_ADMIN, admin)
            putExtra(
                DevicePolicyManager.EXTRA_ADD_EXPLANATION,
                "Фокус попросит подтверждение перед удалением, чтобы блокировку нельзя было снять прямо с телефона."
            )
        }
        startActivity(intent)
    }

    private fun checkServer() {
        binding.serverStatus.text = "Связь с компьютером: проверяю…"
        Thread {
            val status = ScheduleClient.fetchStatus(applicationContext)
            runOnUiThread {
                binding.serverStatus.text = if (status == null) {
                    "Связь с компьютером: нет ответа от сервера"
                } else if (status.blocked) {
                    "Связь с компьютером: есть, бюджет на сегодня исчерпан"
                } else {
                    val min = status.remainingSeconds / 60
                    val sec = status.remainingSeconds % 60
                    "Связь с компьютером: есть, осталось сегодня $min мин $sec сек"
                }
            }
        }.start()
    }
}
