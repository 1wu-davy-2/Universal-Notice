package com.universalnotice.app

import com.universalnotice.app.util.NotifyIds
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * 通知 ID / PendingIntent requestCode 分配校验：
 * - 常驻连接通知 ID 落在消息 seq 区间之外；
 * - 同一消息的深链 / 复制 / 打开链接 requestCode 互不相同；
 * - 复制与打开链接两个前缀区间互不相交；
 * - 连接常驻通知的两个 PendingIntent 与消息动作区间不撞号。
 */
class NotifyIdsTest {

    @Test
    fun connectionIdOutsideMessageSeqRange() {
        // 消息 seq 自增从 1 开始；连接通知 ID 必须是高位固定值，不与常规 seq 冲突
        assertTrue(NotifyIds.CONNECTION_NOTIFICATION_ID > 100_000_000)
        for (seq in 1L..100_000L) {
            assertNotEquals(NotifyIds.CONNECTION_NOTIFICATION_ID, seq.toInt())
        }
    }

    @Test
    fun perMessageSlotCodesAreDistinct() {
        val seq = 42L
        val content = NotifyIds.contentRequestCode(seq)
        val copy0 = NotifyIds.copyRequestCode(seq, 0)
        val copy1 = NotifyIds.copyRequestCode(seq, 1)
        val open0 = NotifyIds.openRequestCode(seq, 0)
        val open1 = NotifyIds.openRequestCode(seq, 1)

        assertNotEquals(content, copy0)
        assertNotEquals(content, open0)
        assertNotEquals(copy0, copy1)
        assertNotEquals(open0, open1)
        assertNotEquals(copy0, open0)
        assertNotEquals(copy1, open1)
    }

    @Test
    fun copyAndOpenRangesAreDisjoint() {
        for (seq in listOf(1L, 7L, 999L, 12_345L, 1_000_001L, 8_765_432L)) {
            for (index in 0..2) {
                assertTrue(NotifyIds.copyRequestCode(seq, index) < 1_500_000_000)
                assertTrue(NotifyIds.openRequestCode(seq, index) >= 1_500_000_000)
            }
        }
    }

    @Test
    fun connectionPendingCodesDoNotClashWithMessageCodes() {
        for (seq in 1L..1000L) {
            assertNotEquals(NotifyIds.CONNECTION_PENDING_OPEN, NotifyIds.contentRequestCode(seq))
            assertNotEquals(NotifyIds.CONNECTION_PENDING_OPEN, NotifyIds.copyRequestCode(seq, 0))
            assertNotEquals(NotifyIds.CONNECTION_PENDING_OPEN, NotifyIds.openRequestCode(seq, 0))
            assertNotEquals(NotifyIds.CONNECTION_PENDING_STOP, NotifyIds.contentRequestCode(seq))
            assertNotEquals(NotifyIds.CONNECTION_PENDING_STOP, NotifyIds.copyRequestCode(seq, 0))
            assertNotEquals(NotifyIds.CONNECTION_PENDING_STOP, NotifyIds.openRequestCode(seq, 0))
        }
        assertNotEquals(NotifyIds.CONNECTION_PENDING_OPEN, NotifyIds.CONNECTION_PENDING_STOP)
    }

    @Test
    fun codesAreStableForSameSeq() {
        assertEquals(NotifyIds.copyRequestCode(99L, 2), NotifyIds.copyRequestCode(99L, 2))
        assertEquals(NotifyIds.openRequestCode(99L, 2), NotifyIds.openRequestCode(99L, 2))
    }
}
