# AgriKnowledge 0.5.0

本地整合验收版，依据《AgriKnowledge_建设工程方案_AI课程与专业知识库重构_20261113》。

Windows用户：完整解压，运行根目录“启动平台.cmd”；无需安装Python。
操作、备份恢复、已实现范围与验收限制见根目录“使用说明.html”。

开发结构：apps/api FastAPI；apps/web React；core SQLite/SIC/课程；workers后台任务。
源码测试：pytest -q（需开发环境依赖）；前端：npm ci、npm run check、npm run build。
生产运行入口为run.py。scripts/preview_server.py只用于隔离的合成验收数据，不能用于正式部署。

本地数据与程序分离，正式部署前应完成原生Windows或目标云环境的独立验收。
