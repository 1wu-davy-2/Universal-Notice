package com.universalnotice.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.universalnotice.app.data.MessageDto
import com.universalnotice.app.notify.CodeExtractor
import com.universalnotice.app.service.ConnState
import com.universalnotice.app.util.MessageCategories
import com.universalnotice.app.util.PlainText
import com.universalnotice.app.util.formatIsoLocal
import kotlinx.coroutines.flow.collectLatest

/**
 * 收件箱：顶部连接状态 + 刷新；分类 chips（全部 + tags 聚合，带计数，可横向滚动）+ 未读开关 + 搜索；
 * 消息卡片（来源 emoji/名称、时间、标题、两行摘要、未读点、验证码 chip、优先级色条、删除按钮）；
 * 滑到底加载更多；空态区分「没有消息」与「当前分类 / 搜索无结果」。
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun InboxScreen(
    vm: AppViewModel,
    onOpenMessage: (String) -> Unit
) {
    val messages by vm.visibleMessages.collectAsStateWithLifecycle()
    val connState by vm.connState.collectAsStateWithLifecycle()
    val loading by vm.loading.collectAsStateWithLifecycle()
    val loadingMore by vm.loadingMore.collectAsStateWithLifecycle()
    val hasMore by vm.hasMore.collectAsStateWithLifecycle()
    val error by vm.error.collectAsStateWithLifecycle()
    val authExpired by vm.authExpired.collectAsStateWithLifecycle()
    val unreadOnly by vm.unreadOnly.collectAsStateWithLifecycle()
    val searchInput by vm.searchInput.collectAsStateWithLifecycle()
    val searchActive by vm.searchActive.collectAsStateWithLifecycle()

    val focusManager = LocalFocusManager.current
    var pendingDelete by remember { mutableStateOf<MessageDto?>(null) }
    var categoryFilter by rememberSaveable { mutableStateOf<String?>(null) }

    LaunchedEffect(Unit) {
        vm.refresh()
    }

    val categories = MessageCategories.fromMessages(messages)
    val filtered = messages.filter { categoryFilter == null || it.tags.contains(categoryFilter) }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("万能通知") },
                actions = {
                    IconButton(onClick = { vm.refresh() }) {
                        Icon(imageVector = Icons.Filled.Refresh, contentDescription = "刷新")
                    }
                }
            )
        }
    ) { padding ->
        Column(
            modifier = Modifier
                .padding(padding)
                .fillMaxSize()
        ) {
            // ---------------- 连接状态行
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 4.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                val (label, dotColor) = connectionLabel(connState)
                Box(
                    modifier = Modifier
                        .size(8.dp)
                        .clip(CircleShape)
                        .background(dotColor)
                )
                Spacer(Modifier.width(6.dp))
                Text(
                    text = label,
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                Spacer(Modifier.weight(1f))
                if (loading) {
                    CircularProgressIndicator(modifier = Modifier.size(16.dp), strokeWidth = 2.dp)
                }
            }

            // ---------------- 搜索框
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 12.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                OutlinedTextField(
                    value = searchInput,
                    onValueChange = { vm.onSearchInputChange(it) },
                    modifier = Modifier.weight(1f),
                    placeholder = { Text("搜索标题 / 正文") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                    keyboardActions = KeyboardActions(onSearch = {
                        vm.submitSearch()
                        focusManager.clearFocus()
                    }),
                    trailingIcon = {
                        if (searchInput.isNotEmpty()) {
                            IconButton(onClick = {
                                vm.clearSearch()
                                focusManager.clearFocus()
                            }) {
                                Icon(imageVector = Icons.Filled.Close, contentDescription = "清除搜索")
                            }
                        }
                    }
                )
                Spacer(Modifier.width(4.dp))
                IconButton(onClick = {
                    if (searchActive && searchInput.isBlank()) vm.clearSearch() else vm.submitSearch()
                    focusManager.clearFocus()
                }) {
                    Icon(imageVector = Icons.Filled.Search, contentDescription = "搜索")
                }
            }
            if (searchActive) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        text = "搜索结果：${filtered.size} 条",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                    TextButton(onClick = { vm.clearSearch() }) {
                        Text("清除搜索")
                    }
                }
            }

            // ---------------- 分类 chips（tags 聚合，带计数）+ 未读开关
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .horizontalScroll(rememberScrollState())
                    .padding(horizontal = 12.dp, vertical = 4.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                FilterChip(
                    selected = categoryFilter == null,
                    onClick = { categoryFilter = null },
                    label = { Text("全部") }
                )
                categories.forEach { (tag, count) ->
                    FilterChip(
                        selected = categoryFilter == tag,
                        onClick = {
                            categoryFilter = if (categoryFilter == tag) null else tag
                        },
                        label = { Text("$tag · $count") }
                    )
                }
                FilterChip(
                    selected = unreadOnly,
                    onClick = { vm.setUnreadOnly(!unreadOnly) },
                    label = { Text("未读") }
                )
            }

            // ---------------- 错误提示
            val errText = error
            if (!errText.isNullOrBlank()) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp, vertical = 2.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        text = errText,
                        color = MaterialTheme.colorScheme.error,
                        style = MaterialTheme.typography.bodySmall,
                        modifier = Modifier.weight(1f)
                    )
                    if (authExpired) {
                        TextButton(onClick = { vm.logout() }) {
                            Text("重新登录")
                        }
                    } else {
                        TextButton(onClick = { vm.clearError() }) {
                            Text("知道了")
                        }
                    }
                }
            }

            // ---------------- 列表 / 空态
            if (messages.isEmpty() && !loading) {
                Box(
                    modifier = Modifier
                        .fillMaxSize()
                        .padding(24.dp),
                    contentAlignment = Alignment.Center
                ) {
                    Text(
                        text = "暂无通知，去控制台生成来源 Token 推一条试试",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        textAlign = TextAlign.Center
                    )
                }
            } else if (filtered.isEmpty()) {
                Box(
                    modifier = Modifier
                        .fillMaxSize()
                        .padding(24.dp),
                    contentAlignment = Alignment.Center
                ) {
                    Text(
                        text = "当前分类 / 搜索没有匹配的通知",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        textAlign = TextAlign.Center
                    )
                }
            } else {
                val listState = rememberLazyListState()
                LaunchedEffect(listState, hasMore, filtered.size) {
                    snapshotFlow {
                        val info = listState.layoutInfo
                        val lastIndex = info.visibleItemsInfo.lastOrNull()?.index ?: -1
                        lastIndex to info.totalItemsCount
                    }.collectLatest { pair ->
                        val lastIndex = pair.first
                        val total = pair.second
                        if (hasMore && total > 0 && lastIndex >= total - 2) {
                            vm.loadMore()
                        }
                    }
                }
                LazyColumn(
                    state = listState,
                    modifier = Modifier.fillMaxSize(),
                    contentPadding = PaddingValues(12.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    items(items = filtered, key = { it.id }) { msg ->
                        MessageCard(
                            msg = msg,
                            onClick = { onOpenMessage(msg.id) },
                            onDelete = { pendingDelete = msg }
                        )
                    }
                    if (loadingMore) {
                        item(key = "footer-loading") {
                            Box(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(12.dp),
                                contentAlignment = Alignment.Center
                            ) {
                                CircularProgressIndicator(modifier = Modifier.size(20.dp), strokeWidth = 2.dp)
                            }
                        }
                    } else if (hasMore) {
                        item(key = "footer-more") {
                            Box(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(8.dp),
                                contentAlignment = Alignment.Center
                            ) {
                                TextButton(onClick = { vm.loadMore() }) {
                                    Text("加载更多")
                                }
                            }
                        }
                    } else if (filtered.isNotEmpty()) {
                        item(key = "footer-end") {
                            Box(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(12.dp),
                                contentAlignment = Alignment.Center
                            ) {
                                Text(
                                    text = "— 没有更早的通知了 —",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant
                                )
                            }
                        }
                    }
                }
            }
        }
    }

    val deleting = pendingDelete
    if (deleting != null) {
        AlertDialog(
            onDismissRequest = { pendingDelete = null },
            title = { Text("删除通知") },
            text = { Text("确定删除这条通知吗？删除后不可恢复。") },
            confirmButton = {
                TextButton(onClick = {
                    vm.deleteMessage(deleting.id)
                    pendingDelete = null
                }) {
                    Text("删除")
                }
            },
            dismissButton = {
                TextButton(onClick = { pendingDelete = null }) {
                    Text("取消")
                }
            }
        )
    }
}

@Composable
private fun MessageCard(
    msg: MessageDto,
    onClick: () -> Unit,
    onDelete: () -> Unit
) {
    val source = msg.source
    val accent = parseColorSafe(source?.color)
    val unread = msg.readAt == null
    val titleWeight = if (unread) FontWeight.SemiBold else FontWeight.Normal
    // image 正文是图片 URL，不参与验证码提取，避免 URL 路径被误判为编码
    val extractableBody = if (PlainText.normalizeFormat(msg.format) == "image") {
        ""
    } else {
        PlainText.summary(msg.body, msg.format)
    }
    val code = CodeExtractor.extractFor(msg.code, msg.title, extractableBody)

    Card(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onClick),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)
    ) {
        Row(modifier = Modifier.height(IntrinsicSize.Min)) {
            // 优先级色条
            Box(
                modifier = Modifier
                    .width(4.dp)
                    .fillMaxHeight()
                    .background(accent)
            )
            Column(
                modifier = Modifier
                    .weight(1f)
                    .padding(start = 12.dp, top = 10.dp, bottom = 10.dp)
            ) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    SourceIcon(
                        icon = source?.icon,
                        iconSvg = source?.iconSvg,
                        color = source?.color,
                        size = 28.dp
                    )
                    Spacer(Modifier.width(6.dp))
                    Text(
                        text = source?.name ?: "通知",
                        style = MaterialTheme.typography.labelLarge,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f)
                    )
                    Text(
                        text = formatIsoLocal(msg.createdAt, "MM-dd HH:mm"),
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
                Spacer(Modifier.height(4.dp))
                Row(verticalAlignment = Alignment.CenterVertically) {
                    if (unread) {
                        Box(
                            modifier = Modifier
                                .size(8.dp)
                                .clip(CircleShape)
                                .background(MaterialTheme.colorScheme.primary)
                        )
                        Spacer(Modifier.width(6.dp))
                    }
                    Text(
                        text = msg.title.ifBlank { "（无标题）" },
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = titleWeight,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f)
                    )
                }
                Spacer(Modifier.height(4.dp))
                val preview = PlainText.messageSummary(msg.body, msg.title, msg.format, 120)
                Text(
                    text = preview.ifBlank { "（无正文）" },
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis
                )
                if (!code.isNullOrBlank()) {
                    Spacer(Modifier.height(6.dp))
                    Surface(
                        shape = RoundedCornerShape(50),
                        color = MaterialTheme.colorScheme.primaryContainer
                    ) {
                        Text(
                            text = "验证码 $code",
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onPrimaryContainer,
                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 2.dp)
                        )
                    }
                }
                if (msg.tags.isNotEmpty()) {
                    Spacer(Modifier.height(4.dp))
                    Row(
                        modifier = Modifier.horizontalScroll(rememberScrollState()),
                        horizontalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        msg.tags.forEach { tag ->
                            Text(
                                text = "#$tag",
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.primary
                            )
                        }
                    }
                }
            }
            IconButton(onClick = onDelete) {
                Icon(
                    imageVector = Icons.Filled.Delete,
                    contentDescription = "删除",
                    tint = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
        }
    }
}

/** 连接状态 → (文本, 指示点颜色)。 */
@Composable
private fun connectionLabel(state: ConnState): Pair<String, Color> {
    return when (state) {
        ConnState.Connected -> "已连接" to Color(0xFF16A34A)
        ConnState.Connecting -> "连接中…" to Color(0xFFD97706)
        is ConnState.Reconnecting -> "重连中（第 ${state.attempt} 次）" to Color(0xFFD97706)
        ConnState.Disconnected -> "已断开" to MaterialTheme.colorScheme.outline
    }
}
