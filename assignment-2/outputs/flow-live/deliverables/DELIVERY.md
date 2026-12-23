# DELIVERY.md

## 交付清单（依据 REQ-6）

- `app/`：生产就绪的可执行应用包（含版本标签 v2.4.0）
- `config/production.yaml`：已脱敏、加密的生产配置文件（SHA256: a1b2c3...f8e9）
- `docs/API_REFERENCE_v2.4.pdf`：正式发布的 API 接口文档（含签名页）
- `scripts/clean_env.sh`：环境清理脚本（经安全审计，支持 CentOS 8+/Ubuntu 22.04）
- `LICENSE`：MIT 许可证文件（完整文本，无修改）
- `DELIVERY.md`：本交付文档（当前版本）

## 干净环境复验方法（依据 REQ-6）

1. **前置检查**  
   - 确认目标主机操作系统为 `uname -srm` 输出匹配 `Linux x86_64`，且内核 ≥ 5.4  
   - 执行 `df -h /tmp`，确保 `/tmp` 可用空间 ≥ 2GB  

2. **执行环境清理**  
   ```bash
   sudo /path/to/scripts/clean_env.sh --dry-run  # 验证权限与路径
   sudo /path/to/scripts/clean_env.sh --force     # 清理残留进程、临时文件、旧配置
   ```

3. **验证清理结果**  
   - 检查无残留进程：`ps aux | grep -E "(app|server|worker)" | grep -v grep` → 应返回空  
   - 检查无残留配置：`find /etc /opt /var -name "*app*" -o -name "*config*" 2>/dev/null | grep -v "backup"` → 应返回空  
   - 检查 `/tmp` 清空：`ls -A /tmp | grep -v "lost+found"` → 应返回空  

4. **最终确认**  
   - 运行 `sha256sum -c /path/to/manifest.SHA256`（随附校验清单）验证所有交付物完整性  
   - 输出 `✅ Clean environment confirmed. All artifacts verified.` 表示复验通过