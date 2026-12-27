package com.universalnotice.app

import android.app.Activity
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.widget.Toast

/**
 * 透明 Activity：通知里「复制」按钮的落地点。
 * 读 extra label/value → 写剪贴板 → Toast「已复制：<value>」→ finish()。
 * 必须用前台 Activity 写剪贴板（Android 10+ 禁止后台服务/广播写剪贴板）。
 */
class CopyActivity : Activity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        try {
            val label = intent?.getStringExtra(EXTRA_LABEL).orEmpty()
            val value = intent?.getStringExtra(EXTRA_VALUE).orEmpty()
            if (value.isEmpty()) {
                Toast.makeText(applicationContext, "没有可复制的内容", Toast.LENGTH_SHORT).show()
            } else {
                val cm = getSystemService(ClipboardManager::class.java)
                if (cm != null) {
                    cm.setPrimaryClip(ClipData.newPlainText(label.ifEmpty { "内容" }, value))
                    Toast.makeText(applicationContext, "已复制：$value", Toast.LENGTH_SHORT).show()
                } else {
                    Toast.makeText(applicationContext, "复制失败", Toast.LENGTH_SHORT).show()
                }
            }
        } catch (e: Exception) {
            Toast.makeText(applicationContext, "复制失败", Toast.LENGTH_SHORT).show()
        }
        finish()
    }

    companion object {
        const val EXTRA_LABEL = "label"
        const val EXTRA_VALUE = "value"

        /** 供 NotificationHelper 构建 PendingIntent.getActivity 用。 */
        fun intent(context: Context, label: String, value: String): Intent =
            Intent(context, CopyActivity::class.java).apply {
                putExtra(EXTRA_LABEL, label)
                putExtra(EXTRA_VALUE, value)
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_NO_ANIMATION)
            }
    }
}
