package com.universalnotice.app

import com.universalnotice.app.data.MessageDto
import com.universalnotice.app.util.MessageCategories
import org.junit.Assert.assertEquals
import org.junit.Test

/** v1.2：收件箱 tags 分类聚合纯函数。 */
class MessageCategoriesTest {

    @Test
    fun countsAndSortsByFrequencyDesc() {
        val tags = listOf(
            listOf("验证码", "告警"),
            listOf("验证码"),
            listOf("验证码", "日报"),
            listOf("告警")
        )
        val result = MessageCategories.countTags(tags)
        assertEquals(listOf("验证码" to 3, "告警" to 2, "日报" to 1), result)
    }

    @Test
    fun tieBreaksByNameAscending() {
        val tags = listOf(listOf("b"), listOf("a"), listOf("c"))
        val result = MessageCategories.countTags(tags)
        assertEquals(listOf("a" to 1, "b" to 1, "c" to 1), result)
    }

    @Test
    fun ignoresBlankTagsAndDedupesSpaces() {
        val tags = listOf(listOf("  ", "  验证码  "), listOf("验证码"))
        val result = MessageCategories.countTags(tags)
        assertEquals(listOf("验证码" to 2), result)
    }

    @Test
    fun takesAtMostMaxCategories() {
        val tags = (1..10).map { listOf("cat$it") }
        val result = MessageCategories.countTags(tags).take(MessageCategories.MAX_CATEGORIES)
        assertEquals(MessageCategories.MAX_CATEGORIES, result.size)
    }

    @Test
    fun fromMessagesMapsTags() {
        val messages = listOf(
            MessageDto(id = "1", seq = 1, title = "a", tags = listOf("验证码", "备份")),
            MessageDto(id = "2", seq = 2, title = "b", tags = listOf("备份")),
            MessageDto(id = "3", seq = 3, title = "c", tags = emptyList())
        )
        val result = MessageCategories.fromMessages(messages)
        assertEquals(listOf("备份" to 2, "验证码" to 1), result)
    }

    @Test
    fun emptyInput() {
        assertEquals(emptyList<Pair<String, Int>>(), MessageCategories.countTags(emptyList()))
        assertEquals(emptyList<Pair<String, Int>>(), MessageCategories.fromMessages(emptyList()))
    }
}
