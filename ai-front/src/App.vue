<template>
  <div class="container" :class="{ dark: isDark }">
    <h2 class="title">多模型通用AI问答｜PDF 知识库版</h2>

    <!-- 新增：暗黑模式切换按钮 -->
    <div class="theme-toggle">
      <button @click="toggleTheme" class="btn btn-theme">
        {{ isDark ? "浅色模式" : "暗黑模式" }}
      </button>
    </div>

    <!-- 功能切换区 -->
    <div class="control-bar">
      <label class="radio-item">
        <input type="radio" v-model="chatMode" value="normal" /> 普通对话
      </label>
      <label class="radio-item">
        <input type="radio" v-model="chatMode" value="pdf" /> PDF知识库问答
      </label>

      <div v-if="chatMode === 'pdf'" class="pdf-ctrl">
        <select v-model="searchType" class="select">
          <option value="full">全文检索</option>
          <option value="faiss">FAISS向量检索</option>
        </select>
        <input ref="fileRef" type="file" accept=".pdf" multiple @change="uploadPdf" class="file-input" />
        <button @click="clearKB" class="btn btn-warning">清空知识库</button>
      </div>
    </div>

    <!-- 聊天区域 -->
    <div ref="chatWrap" class="chat-box">
      <div v-for="(item, idx) in chatList" :key="idx" class="msg-item">
        <p :class="['msg-role', item.role === '我' ? 'self' : 'ai']">
          {{ item.role }}：
        </p>
        <p class="msg-content">{{ item.content }}</p>
      </div>
    </div>

    <!-- 输入区域 -->
    <div class="input-bar">
      <select v-model="selectModel" class="select">
        <option value="doubao">豆包方舟大模型</option>
        <option value="zhipu">智谱GLM大模型</option>
        <option value="qwen">通义千问</option>
      </select>
      <input
        v-model="inputMsg"
        placeholder="请输入你的问题..."
        class="input-box"
        :disabled="loading"
      />
      <button @click="sendMsg" class="btn btn-primary" :disabled="loading">
        {{ loading ? "回复中..." : "发送" }}
      </button>
    </div>
  </div>
</template>

<script setup>
import { ref, nextTick, onMounted, watch } from 'vue'
import axios from 'axios'

// 基础变量
const inputMsg = ref('')
const selectModel = ref('doubao')
const chatList = ref([])
const chatMode = ref('normal')
const searchType = ref('full')
const fileRef = ref(null)
const chatWrap = ref(null)
const loading = ref(false)

// 新增：暗黑模式状态，从本地存储读取
const isDark = ref(localStorage.getItem('theme') === 'dark')

// 接口基础地址
const baseUrl = 'http://127.0.0.1:5000'

// 页面加载读取本地聊天记录
onMounted(() => {
  const history = localStorage.getItem('ai_chat_history')
  if (history) {
    chatList.value = JSON.parse(history)
  }
})

// 聊天记录本地持久化
watch(
  chatList,
  (newVal) => {
    localStorage.setItem('ai_chat_history', JSON.stringify(newVal))
  },
  { deep: true }
)

// 暗黑模式切换函数
function toggleTheme() {
  isDark.value = !isDark.value
  localStorage.setItem('theme', isDark.value ? 'dark' : 'light')
}

// 上传PDF
async function uploadPdf() {
  if (!fileRef.value.files.length) return
  const form = new FormData()
  Array.from(fileRef.value.files).forEach((file) => {
    form.append('pdf', file)
  })

  try {
    const res = await axios.post(`${baseUrl}/api/upload_pdf`, form)
    alert(res.data.msg)
  } catch (err) {
    const msg = err.response?.data?.msg || '文件上传失败，请检查网络或文件'
    alert(`上传失败：${msg}`)
  } finally {
    fileRef.value.value = ''
  }
}

// 清空知识库
async function clearKB() {
  try {
    await axios.post(`${baseUrl}/api/clear_kb`)
    alert('知识库已清空')
  } catch (err) {
    alert('清空知识库失败')
  }
}

// 发送消息 + SSE流式对话
async function sendMsg() {
  const text = inputMsg.value.trim()
  if (!text || loading.value) return

  loading.value = true
  chatList.value.push({ role: '我', content: text })
  const aiItem = { role: 'AI', content: '正在思考中…' }
  chatList.value.push(aiItem)

  await nextTick()
  chatWrap.value.scrollTop = chatWrap.value.scrollHeight

  const apiUrl = chatMode.value === 'normal' ? '/api/chat_stream' : '/api/chat_pdf_stream'
  const payload = chatMode.value === 'pdf'
    ? { model: selectModel.value, msg: text, search_type: searchType.value }
    : { model: selectModel.value, msg: text }

  try {
    const res = await fetch(`${baseUrl}${apiUrl}`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify(payload)
    })

    if (!res.ok) {
      if (res.status === 429) {
        aiItem.content = '请求过于频繁，请稍后再试'
      } else {
        aiItem.content = '服务异常，请稍后重试'
      }
      return
    }

    aiItem.content = ''
    const reader = res.body.getReader()
    const decoder = new TextDecoder('utf-8')

    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      aiItem.content += decoder.decode(value)
      chatWrap.value.scrollTop = chatWrap.value.scrollHeight
    }
  } catch (err) {
    aiItem.content = '网络异常，请求失败'
    console.error('请求错误：', err)
  } finally {
    loading.value = false
    inputMsg.value = ''
  }
}
</script>

<style scoped>
/* 基础样式 */
.container {
  max-width: 720px;
  margin: 30px auto;
  padding: 0 20px;
  font-family: "Microsoft Yahei", sans-serif;
  background-color: #fff;
  color: #333;
  min-height: 100vh;
  transition: all 0.3s ease;
}

.container.dark {
  background-color: #1a1a1a;
  color: #e0e0e0;
}

.title {
  text-align: center;
  font-size: 22px;
  margin-bottom: 20px;
}

.container.dark .title {
  color: #fff;
}

/* 暗黑模式切换按钮 */
.theme-toggle {
  text-align: right;
  margin-bottom: 10px;
}

.btn-theme {
  background-color: transparent;
  border: 1px solid #ccc;
  padding: 5px 10px;
  border-radius: 4px;
  cursor: pointer;
}

.container.dark .btn-theme {
  border-color: #555;
  color: #e0e0e0;
}

/* 控制栏 */
.control-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 16px;
  margin-bottom: 12px;
  font-size: 15px;
}

.radio-item {
  cursor: pointer;
}

.pdf-ctrl {
  display: flex;
  align-items: center;
  gap: 8px;
}

.select {
  padding: 5px 8px;
  border: 1px solid #ddd;
  border-radius: 4px;
  outline: none;
}

.container.dark .select {
  background-color: #333;
  color: #e0e0e0;
  border-color: #555;
}

.btn {
  padding: 5px 12px;
  border: none;
  border-radius: 4px;
  cursor: pointer;
  transition: background 0.2s;
}

.btn-primary {
  background-color: #409eff;
  color: #fff;
}
.btn-primary:disabled {
  background-color: #94c8ff;
  cursor: not-allowed;
}

.btn-warning {
  background-color: #f56c6c;
  color: #fff;
}

.container.dark .btn-warning {
  background-color: #cc4c4c;
}

.file-input {
  font-size: 14px;
}

/* 聊天盒子 */
.chat-box {
  border: 1px solid #e5e7eb;
  height: 460px;
  overflow-y: auto;
  padding: 15px;
  border-radius: 8px;
  background-color: #f9fafb;
  margin-bottom: 15px;
}

.container.dark .chat-box {
  background-color: #2a2a2a;
  border-color: #444;
}

.msg-item {
  margin: 12px 0;
  line-height: 1.6;
}

.msg-role {
  font-weight: bold;
  margin-bottom: 4px;
}
.msg-role.self {
  color: #409eff;
}
.msg-role.ai {
  color: #67c23a;
}

.msg-content {
  margin: 0;
  white-space: pre-wrap;
}

/* 输入栏 */
.input-bar {
  display: flex;
  align-items: center;
  gap: 10px;
}

.input-box {
  flex: 1;
  padding: 8px 12px;
  border: 1px solid #ddd;
  border-radius: 4px;
  outline: none;
  font-size: 15px;
}
.input-box:disabled {
  background: #f5f5f5;
}

.container.dark .input-box {
  background-color: #333;
  color: #e0e0e0;
  border-color: #555;
}
.container.dark .input-box:disabled {
  background-color: #444;
}
</style>