# DELIVERY.md

## 交付清单（依据 REQ-6）

- `app/`：生产就绪应用代码（含 `Dockerfile`、`docker-compose.yml`、`.env.example`）
- `docs/ARCHITECTURE.md`：系统架构图与模块说明
- `scripts/clean-env.sh`：环境清理脚本（幂等、无副作用）
- `scripts/verify-clean.sh`：干净环境复验脚本（返回码 0 表示通过）
- `config/secrets-template.yaml`：脱敏配置模板（不含真实密钥）
- `LICENSE`：MIT 许可证文件
- `README.md`：含快速启动、依赖说明与支持渠道

## 干净环境复验方法（依据 REQ-6）

执行以下步骤验证目标环境处于干净状态：

1. **确认无残留服务**  
   ```bash
   docker ps -q --filter "name=^app-" | wc -l | grep -q "^0$"
   ```

2. **确认无残留网络与卷**  
   ```bash
   [ $(docker network ls -q --filter "name=^app-network$" | wc -l) -eq 0 ] && \
   [ $(docker volume ls -q --filter "name=^app-data$" | wc -l) -eq 0 ]
   ```

3. **确认无敏感配置残留**  
   ```bash
   ! find /opt/app /etc/app ~/.app 2>/dev/null -name "*.yaml" -o -name "*.env" | xargs -r grep -l "SECRET_KEY\|API_TOKEN" 2>/dev/null | grep -q .
   ```

4. **运行复验脚本（推荐）**  
   ```bash
   chmod +x scripts/verify-clean.sh && ./scripts/verify-clean.sh
   # 成功时输出 "✅ Clean environment verified"，退出码为 0
   ```

> ✅ 所有复验步骤均幂等、只读、不修改系统状态。