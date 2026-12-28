package com.universalnotice.app.util

import com.universalnotice.app.data.MessageDto

/**
 * 收件箱分类聚合（纯 Kotlin，可 JVM 单测，不引用 Android 框架类）。
 *
 * 分类来源：消息 `tags` 去重聚合，按出现次数降序、名称升序排平，取前 N 个。
 */
object MessageCategories {

    /** 分类 chip 最多展示数量。 */
    const val MAX_CATEGORIES = 8

    /**
     * 把多条消息的 tags 聚合成 `(分类名, 出现次数)`；忽略空白 tag；
     * 次数降序，次数相同按名称升序。
     */
    fun countTags(tagLists: List<List<String>>): List<Pair<String, Int>> {
        val counts = LinkedHashMap<String, Int>()
        tagLists.forEach { tags ->
            tags.forEach { raw ->
                val tag = raw.trim()
                if (tag.isNotEmpty()) {
                    counts[tag] = (counts[tag] ?: 0) + 1
                }
            }
        }
        return counts.entries
            .sortedWith(
                compareByDescending<Map.Entry<String, Int>> { it.value }
                    .thenBy { it.key }
            )
            .map { it.key to it.value }
    }

    /** 从消息列表聚合分类，最多取 [max] 个。 */
    fun fromMessages(messages: List<MessageDto>, max: Int = MAX_CATEGORIES): List<Pair<String, Int>> =
        countTags(messages.map { it.tags }).take(max)
}
