package com.universalnotice.app.notify

/**
 * 验证码提取（纯 Kotlin，可 JVM 单测）。
 *
 * 契约（docs/02 §5）：先匹配关键词邻近，无关键词不做裸 6 位数字提取。
 * 另外兼容带字母前缀的编码（如 `G-482913`）—— 它不是裸数字，不会误伤订单号/价格。
 */
object CodeExtractor {

    /**
     * 关键词 + 邻近（≤12 个非数字字符）的 4–8 位数字或字母数字组合。
     * 例：验证码：123456 / 您的校验码是 482913 / Your verification code is 123456 / OTP: 9283
     */
    private val KEYWORD_CODE = Regex(
        "(?:验证码|校验码|动态码|确认码|verification\\s*code|verify\\s*code|passcode|code|otp)[^\\d]{0,12}([0-9]{4,8}|[A-Za-z0-9]{4,8})",
        RegexOption.IGNORE_CASE
    )

    /** 字母前缀编码：G-482913 / AB-123456。 */
    private val PREFIXED_CODE = Regex("(?<![A-Za-z0-9])[A-Za-z]{1,4}-\\d{4,8}(?![A-Za-z0-9])")

    /** 提取验证码；无命中返回 null。 */
    fun extract(text: String): String? {
        if (text.isEmpty()) return null
        val m = KEYWORD_CODE.find(text)
        if (m != null) {
            val value = m.groupValues[1].trim()
            if (value.isNotEmpty()) return value
        }
        val p = PREFIXED_CODE.find(text)
        if (p != null) {
            return p.value.trim()
        }
        return null
    }
}
