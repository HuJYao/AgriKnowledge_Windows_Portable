# AgriKnowledge 0.5.0

本地整合验收版，依据《AgriKnowledge_建设工程方案_AI课程与专业知识库重构_20261113》。

Windows用户：完整解压，运行根目录“启动平台.cmd”；无需安装Python。
操作、备份恢复、已实现范围与验收限制见根目录“使用说明.html”。

开发结构：apps/api FastAPI；apps/web React；core SQLite/SIC/课程；workers后台任务。
源码测试：pytest -q（需开发环境依赖）；前端：npm ci、npm run check、npm run build。
生产运行入口为run.py。scripts/preview_server.py只用于隔离的合成验收数据，不能用于正式部署。

本地数据与程序分离，正式部署前应完成原生Windows或目标云环境的独立验收。


## 师生入口与教学流程

打开平台后选择教师或学生入口，或使用同一地址加上 `?portal=teacher` 和 `?portal=student`。正式部署按账号角色校验登录。本机免登录使用独立测试身份。同一浏览器配置文件共用会话，同时测试两种身份请用两个浏览器配置文件。

学生在「课程学习」中可以先加入将要学习的课程，也可以选课并立即学习。打开课程开始学习后，课程进入「正在学习」，全部单元的学习思考提交后进入「已完成」。个人笔记按学生、课程和单元保存。「作业与反馈」可以新建、保存、提交和修订作业。任课教师在「审核与批改」批改提交版本，学生可查看批语和分数。

## 本地及云端 MySQL

本地正式账号部署使用 `deploy/compose.mysql.yml`。在终端环境中设置随机的 URL 安全 `MYSQL_PASSWORD` 后，从 app 目录运行 `docker compose -f deploy/compose.mysql.yml up --build -d`。MySQL 服务在容器网络内创建独立的 agri_knowledge 数据库。首次部署运行 `docker compose -f deploy/compose.mysql.yml exec app python manage.py setup-teaching` 创建管理员。访问 http://127.0.0.1:8000 。

云端使用 `deploy/compose.tencent.yml`，为已创建的外部数据库设置 `DATABASE_URL=mysql+pymysql://用户名:URL编码后的密码@主机:3306/agri_knowledge?charset=utf8mb4`，同时配置该文件要求的域名和对象存储变量。数据库连接的 TLS 设置应使用云服务商提供的 CA 和连接参数。首次启动在指定库创建业务表。课程结构、知识条目、解析正文、选课、笔记、作业和批改记录保存在关系数据库，附件原件由本地文件卷或云端对象存储保存。备份需同时涵盖数据库和附件存储。Windows 便携测试版继续使用 SQLite。现有 SQLite 数据迁移属于单独的部署操作。
