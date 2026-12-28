package com.universalnotice.app.notify

/**
 * 验证码 / 密钥提取（纯 Kotlin，可 JVM 单测）。
 *
 * 规则（v1.2 扩充）：
 * - 中文关键词：验证码 / 校验码 / 动态码 / 确认码 / 安全码 / 登录码 / 激活码 / 提取码 / 邀请码 / 口令；
 * - 英文关键词：verification code / verify code / security code / login code / one-time code /
 *   one time code / OTP / passcode / pin / code（大小写不敏感）；
 * - 关键词邻近（≤12 个非字母数字字符）的 4–8 位数字或字母数字组合；
 * - 字母前缀编码：G-482913 / ABC-123456；
 * - 常见密钥格式：sk- / sk_live_ / sk_test_ / ghp_ / gho_ / github_pat_ / AKIA / xoxb-；
 * - 无关键词不做裸 6 位数字提取，避免误伤订单号 / 价格。
 */
object CodeExtractor {

    private const val CHINESE_KEYWORDS =
        "验证码|校验码|动态码|确认码|安全码|登录码|激活码|提取码|邀请码|口令"

    private const val ENGLISH_KEYWORDS =
        "verification\\s+code|verify\\s+code|security\\s+code|login\\s+code|one[- ]time\\s+code|" +
            "otp|passcode|\\bpin\\b|\\bcode\\b"

    /** 关键词与编码之间的连接符：空白 / 冒号等标点 / 常见英文连接词（is、are、was…）。 */
    private const val CONNECTORS =
        "(?:\\s|[:：=是为\\-/]|\\b(?:is|are|was|were|be|equals?)\\b){0,12}"

    /** 关键词 + 邻近连接符（≤12 个连接单元）的 4–8 位数字或含数字的字母数字组合。 */
    private val KEYWORD_CODE = Regex(
        "(?:$CHINESE_KEYWORDS|$ENGLISH_KEYWORDS)$CONNECTORS" +
            "([0-9]{4,8}|(?=[A-Za-z0-9]{0,7}\\d)[A-Za-z0-9]{4,8})(?![A-Za-z0-9])",
        RegexOption.IGNORE_CASE
    )

    /** 字母前缀编码：G-482913 / AB-123456。 */
    private val PREFIXED_CODE = Regex("(?<![A-Za-z0-9])[A-Za-z]{1,4}-\\d{4,8}(?![A-Za-z0-9])")

    /** 常见密钥格式：长前缀 + 足量随机字符，避免把普通单词当密钥。 */
    private val SECRET_KEY = Regex(
        "(?:sk_live_|sk_test_|sk-|ghp_|gho_|github_pat_|AKIA|xoxb-)[A-Za-z0-9_-]{16,}"
    )

    /** 提取验证码 / 密钥；无命中返回 null。保持 v1.1 兼容。 */
    fun extract(text: String?): String? {
        if (text.isNullOrEmpty()) return null

        val secret = SECRET_KEY.find(text)
        if (secret != null) {
            return secret.value.trim()
        }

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

    /**
     * 显式 code 字段优先：[explicitCode] 非空直接返回；否则在 [title] + [body] 里正则提取。
     */
    fun extractFor(explicitCode: String?, title: String, body: String?): String? {
        val explicit = explicitCode?.trim().orEmpty()
        if (explicit.isNotEmpty()) return explicit
        return extract("$title\n${body.orEmpty()}")
    }

    /** 重载：显式 code 优先，否则在整段文本里提取。 */
    fun extractFor(explicitCode: String?, text: String?): String? {
        val explicit = explicitCode?.trim().orEmpty()
        if (explicit.isNotEmpty()) return explicit
        return extract(text)
    }
}
