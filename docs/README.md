---
pageLayout: home
title: 欢迎
config:
  - type: banner
    banner: /images/banner.svg
    bannerMask: 0.35
    hero:
      name: SkillHub
      tagline: 本地 AI Skill 管理平台
      text: 用 Adapter 定义能力，用 Skill 描述能力，再一次同步给所有 Agent。
      actions:
        - theme: brand
          text: 快速开始
          link: /guide/quick-start/
        - theme: alt
          text: 查看源码
          link: https://github.com/PopCandier/SkillHub
  - type: features
    title: 为什么用 SkillHub
    description: 把「能力」从各个 Agent 里抽出来，统一管理、统一调用。
    features:
      - title: 一个文件就是一个 Adapter
        details: 只写 plugin/<id>/adapter.py，进程、端口、并发、日志全部由平台托管，不需要写启动代码。
      - title: 能力定义在代码里
        details: 参数、返回值、说明由 @skill 装饰器声明，平台只读不写，避免界面与代码不一致。
      - title: 四种接入方式
        details: 进程内实现、调用外部 HTTP、嵌入现有 Web 服务、执行本地命令行，按顺手的方式接。
      - title: 组合成更强的 Skill
        details: 画布上把多个 Skill 串成链路，对外仍是一个普通 Skill，Agent 只需调用一次。
      - title: 任务可追踪
        details: 每次调用都有记录：参数、返回、耗时、错误、真实进程日志，失败原因一眼可见。
      - title: 一次配置，所有 Agent 可用
        details: 同步到 Claude Code、OpenCode、Codex、DeepSeek Harness，也可以直接被 HTTP 调用。
  - type: text-image
    title: 四层结构，各管一件事
    description: 概念分清楚，用起来就不会乱。
    image: /images/layers.svg
    width: 480
    list:
      - title: Agent
        description: 真正干活的一方，比如 Claude Code、Codex。它只需要知道「有哪些 Skill」。
      - title: Skill
        description: 能力的说明书：叫什么、要什么参数、返回什么。由代码定义，平台不可编辑。
      - title: Adapter
        description: 能力的实现，一个目录一个 adapter.py，里面可以有多个 Skill。
      - title: Environment
        description: Python 解释器与依赖，可被多个 Adapter 共享，换机器只改这一处。
  - type: text-image
    title: 任务记录能追到根上
    description: 不用再翻终端找报错。
    image: /images/task.svg
    width: 480
    list:
      - 任务按天分文件保存，选一天就能看当天全部调用
      - 失败时错误信息里带真实异常，例如 FileNotFoundError: 图片不存在
      - 每次调用单独一份日志，文件名就是任务 ID
      - 组合任务只落一条记录，展开是完整执行链路
      - 长任务可以异步执行，随时看进度、取消或重跑
  - type: features
    title: 现在就能用
    description: 已完成并验证的功能，细节见指南。
    features:
      - title: 异步与队列
        details: Skill 可声明 mode="async"，调用立即返回任务 ID；同一 Adapter 按并发上限排队。
      - title: 可协作取消
        details: 长任务里调用 ctx.check_cancelled()，平台发出取消后能真正提前退出。
      - title: 生命周期回调
        details: on_complete / on_error / on_cancel 可挂多个，按顺序执行，失败只记日志不影响结果。
      - title: 工作区隔离
        details: 每个 Adapter、每个组合 Skill 都有独立工作区，可浏览、预览、上传、删除。
---
