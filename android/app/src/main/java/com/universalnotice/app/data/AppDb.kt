package com.universalnotice.app.data

import android.content.Context
import androidx.room.Dao
import androidx.room.Database
import androidx.room.Entity
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.PrimaryKey
import androidx.room.Query
import androidx.room.Room
import androidx.room.RoomDatabase
import androidx.room.migration.Migration
import kotlinx.coroutines.flow.Flow

/**
 * 本地缓存消息：seq 主键 + Message 全部字段（source 展开为列，同时保留 sourceJson/tagsJson/actionsJson 原样 JSON）。
 */
@Entity(tableName = "messages")
data class MessageEntity(
    @PrimaryKey val seq: Long,
    val id: String,
    val sourceId: Long,
    val sourceSlug: String,
    val sourceName: String,
    val sourceIcon: String,
    val sourceColor: String,
    val title: String,
    val body: String,
    val format: String,
    val priority: Int,
    val tagsJson: String,
    val actionsJson: String,
    val sourceJson: String,
    val clickUrl: String?,
    val code: String?,
    val createdAt: String,
    val updatedAt: String,
    val expiresAt: String?,
    val readAt: String?,
    val notifyAt: String? = null,
    val notifiedAt: String? = null
)

@Entity(tableName = "sources")
data class SourceEntity(
    @PrimaryKey val id: Long,
    val slug: String,
    val name: String,
    val icon: String,
    val color: String,
    val defaultPriority: Int,
    val enabled: Boolean,
    val tokenPrefix: String,
    val createdAt: String
)

@Dao
interface MessageDao {

    @Query("SELECT * FROM messages ORDER BY seq DESC")
    fun observeAll(): Flow<List<MessageEntity>>

    @Query("SELECT * FROM messages WHERE id = :id LIMIT 1")
    fun observeById(id: String): Flow<MessageEntity?>

    @Query("SELECT * FROM messages ORDER BY seq DESC LIMIT :limit")
    suspend fun recent(limit: Int): List<MessageEntity>

    @Query("SELECT * FROM messages WHERE seq = :seq LIMIT 1")
    suspend fun bySeq(seq: Long): MessageEntity?

    @Query("SELECT * FROM messages WHERE id = :id LIMIT 1")
    suspend fun byId(id: String): MessageEntity?

    @Query("SELECT MIN(seq) FROM messages")
    suspend fun minSeq(): Long?

    @Query("SELECT MAX(seq) FROM messages")
    suspend fun maxSeq(): Long?

    @Query("SELECT COUNT(*) FROM messages WHERE readAt IS NULL")
    fun observeUnreadCount(): Flow<Int>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsert(entity: MessageEntity)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertAll(items: List<MessageEntity>)

    @Query("DELETE FROM messages WHERE seq = :seq")
    suspend fun deleteBySeq(seq: Long)

    @Query("DELETE FROM messages WHERE id = :id")
    suspend fun deleteById(id: String)

    @Query("UPDATE messages SET readAt = :readAt, updatedAt = :updatedAt WHERE id = :id")
    suspend fun setReadAt(id: String, readAt: String?, updatedAt: String)

    @Query("UPDATE messages SET readAt = :readAt WHERE seq = :seq")
    suspend fun setReadAtBySeq(seq: Long, readAt: String?)

    @Query("UPDATE messages SET readAt = :readAt WHERE readAt IS NULL")
    suspend fun markAllRead(readAt: String)

    @Query("UPDATE messages SET readAt = :readAt WHERE sourceId = :sourceId AND readAt IS NULL")
    suspend fun markSourceRead(sourceId: Long, readAt: String)

    @Query("DELETE FROM messages")
    suspend fun clear()
}

@Dao
interface SourceDao {

    @Query("SELECT * FROM sources ORDER BY id ASC")
    fun observeAll(): Flow<List<SourceEntity>>

    @Query("SELECT * FROM sources ORDER BY id ASC")
    suspend fun all(): List<SourceEntity>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertAll(items: List<SourceEntity>)

    @Query("DELETE FROM sources")
    suspend fun clear()
}

@Database(
    entities = [MessageEntity::class, SourceEntity::class],
    version = 2,
    exportSchema = false
)
abstract class AppDatabase : RoomDatabase() {

    abstract fun messageDao(): MessageDao
    abstract fun sourceDao(): SourceDao

    companion object {
        /**
         * v1 → v2：messages 表新增 notify_at / notified_at 两列（可空，默认 NULL）。
         * 已读状态与既有消息数据保留不动。
         */
        val MIGRATION_1_2 = object : Migration(1, 2) {
            override fun migrate(database: androidx.sqlite.db.SupportSQLiteDatabase) {
                database.execSQL("ALTER TABLE messages ADD COLUMN notifyAt TEXT")
                database.execSQL("ALTER TABLE messages ADD COLUMN notifiedAt TEXT")
            }
        }

        fun create(context: Context): AppDatabase =
            Room.databaseBuilder(context.applicationContext, AppDatabase::class.java, "unotify.db")
                .addMigrations(MIGRATION_1_2)
                .build()
    }
}
