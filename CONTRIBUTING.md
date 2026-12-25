# 维护、首次入库与发布

## 首次私有仓库

从经过核验的独立源码目录开始。管理员确认所有者与仓库名，以 Private 和空仓库创建。核对登录身份、可见性与实际远端地址。不要在包含工作日志、其他项目或备份的父目录执行 git add。不要把令牌嵌在 URL 中。

```bash
git init -b main
git add --pathspec-from-file=config/source-files.txt
git update-index --chmod=+x scripts/python scripts/*.sh tests/*.sh
git diff --cached --stat
git diff --cached --check
python3 scripts/package_source.py
python3 scripts/check_release.py
```

确认暂存路径与清单一致，复查内容、版权来源、敏感信息及作者身份。通过后首次提交，请核实 HTTPS 远端地址，维护自己的副本时替换目标仓库。若远端已有提交，停止并查清来源，禁止强推。

```bash
git commit -m "Import verified Wren Context baseline and deployment guides"
git remote add origin https://github.com/baopin/wren-context.git
git remote -v
git ls-remote origin
git push -u origin main
git rev-parse HEAD
git ls-remote origin refs/heads/main
```

最后两条输出的提交号应一致，再从空目录 clone 复核。运行账户用只读仓库权限，写入权限仅给维护人员。建议启用分支保护、变更评审和密钥扫描。首个可重复部署的版本通过验收后再打标签。

## 日常改动

- 从已同步的 main 拉出短期分支。每个改动说明影响的用户任务、变更范围、风险、测试与回退方法。保持应用、引擎、前端来源版本分别登记。
- 增删文件时明确暂存目标，审核 `git ls-files` 输出后，使用下列跨平台命令按 Git 索引重建清单，再暂存该清单。源码归档读取磁盘，提交前确保已暂存文件与工作树一致。
- 数值分析增加独立对照，权限变更检查缓存与旧票据，界面变更执行[主题规范](docs/development/DEVELOPMENT.md#ui-style)。数据库变更须提供旧数据演练与回退说明。
- 更新[变更日志](CHANGELOG.md)的未发布段，记录新增、修复、兼容性、参数、迁移、验收和遗留问题。发布后登记日期、提交与镜像摘要，避免用同名标签覆盖旧制品。

```bash
python3 -c "from pathlib import Path; import subprocess; p=subprocess.check_output(['git','ls-files','-z']).decode().split(chr(0)); Path('config/source-files.txt').write_bytes((chr(10).join(sorted(filter(None,p)))+chr(10)).encode())"
git add config/source-files.txt
python3 scripts/package_source.py
python3 scripts/check_release.py
```

按[验收指南](docs/testing/ACCEPTANCE.md)验证干净检出与恢复，不把 CI、文档检查或单项回归等同于业务验收。

开发时参考[模块定位](docs/development/DEVELOPMENT.md)。提交前完成[静态与隔离检查](docs/testing/ACCEPTANCE.md#testing)，按[发布检查表](docs/testing/ACCEPTANCE.md#release)交接。
