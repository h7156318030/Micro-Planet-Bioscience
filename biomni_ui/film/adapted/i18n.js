/* Chinese labels for the re-created window (biomni_ui/film/adapted). A film in Chinese sets window.FILM_LANG = 'zh' before this runs; then every English label the window draws
   is replaced by its Chinese text as it appears. What the session said (the messages, the code, the output) is never touched: only exact labels and a few patterns are. */
;(() => {
  if (window.FILM_LANG !== 'zh') return
  const EXACT = {
    'Micro-Planet Bioscience': 'Micro-Planet Bioscience',
    File: '文件',
    Session: '会话',
    View: '视图',
    Help: '帮助',
    Ready: '就绪',
    Project: '项目',
    'Quick task': '快速任务',
    'New task': '新任务',
    Files: '文件',
    Library: '资料库',
    'Resource center': '资源中心',
    Schedules: '定时任务',
    Compute: '计算',
    Sessions: '会话',
    Today: '今天',
    Done: '完成',
    Notebook: '笔记本',
    Agent: '智能体',
    'Main Agent': '主智能体',
    Python: 'Python',
    output: '输出',
    Output: '输出',
    completed: '已完成',
    Completed: '已完成',
    running: '运行中',
    failed: '失败',
    Play: '播放',
    Pause: '暂停',
    Replay: '回放',
    'Research film': '研究短片',
    'Optimise the question': '优化问题',
    'Reference files, skills and sessions': '引用文件、技能和会话',
    'Ask a follow-up (Enter to send, @ to cite, / for commands, drop files here)': '继续提问（Enter 发送，@ 引用，/ 命令，可拖入文件）',
    'Ask a follow-up (Enter to send, @ to cite, / for commands, 1 for the previous question, drop files here)': '继续提问（Enter 发送，@ 引用，/ 命令，按 1 取回上一个问题，可拖入文件）',
    'Ask anything': '提问',
    'Open notebook': '打开笔记本',
    'Select model': '选择模型',
    'Send message': '发送',
    'User request': '用户请求',
    'Agent response': '智能体回答',
    'Recorded session · reconstructed actions · time compressed': '已记录的会话 · 复原的操作 · 时间已压缩',
    Download: '下载',
    Mention: '提及',
    Render: '预览',
    Source: '源码',
    Cancel: '取消',
    Open: '打开',
    Save: '保存',
    Name: '名称',
    Size: '大小',
    Kind: '类型',
    'Open source': '开源',
    'Local-first': '本地优先',
    Reproducible: '可复现',
    'Made with Micro-Planet Bioscience': '由 Micro-Planet Bioscience 制作',
    'Research you can replay': '可以回放的研究',
    Python: 'Python',
    Copy: '复制',
    Calls: '调用',
    Plan: '计划',
    High: '高',
    Medium: '中',
    Low: '低',
  }
  const RULES = [
    [/^· Replay$/, '· 回放'],
    [/^· Research film$/, '· 研究短片'],
    [/^Elapsed (.+)$/, '用时 $1'],
    [/^Sent (.+)$/, '发送于 $1'],
    [/^Completed (.+)$/, '完成于 $1'],
    [/^step (\d+)\/(\d+)$/, '第 $1/$2 步'],
    [/^GENERATED · (\d+)$/, '生成的文件 · $1'],
    [/^\+(\d+) more$/, '另有 $1 项'],
    [/^· (\d+) running$/, '· $1 个运行中'],
    [/^Session #(\d+)$/, '会话 #$1'],
    [/^(\d+) selected$/, '已选 $1 项'],
  ]
  const tr = (s) => {
    const t = s.trim()
    if (!t) return s
    if (Object.prototype.hasOwnProperty.call(EXACT, t)) return s.replace(t, EXACT[t])
    for (const [re, out] of RULES) if (re.test(t)) return s.replace(t, t.replace(re, out))
    return s
  }
  const ATTRS = ['aria-label', 'title', 'placeholder', 'alt']
  const fix = (root) => {
    if (!root) return
    if (root.nodeType === 3) {
      const next = tr(root.data)
      if (next !== root.data) root.data = next
      return
    }
    if (root.nodeType !== 1) return
    if (/^(SCRIPT|STYLE|CODE|PRE)$/.test(root.tagName) || root.closest?.('pre, code, .agent-markdown, .dv-code, .dv-output')) return
    for (const a of ATTRS) {
      const v = root.getAttribute?.(a)
      if (v) {
        const next = tr(v)
        if (next !== v) root.setAttribute(a, next)
      }
    }
    for (const child of root.childNodes) fix(child)
  }
  const start = () => {
    document.documentElement.lang = 'zh-CN'
    fix(document.body)
    new MutationObserver((records) => {
      for (const r of records) {
        if (r.type === 'characterData') fix(r.target)
        else if (r.type === 'attributes') fix(r.target)
        else r.addedNodes.forEach(fix)
      }
    }).observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRS })
  }
  if (document.body) start()
  else document.addEventListener('DOMContentLoaded', start)
})()
