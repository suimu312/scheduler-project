# 命令行文本统计工具

一个轻量级命令行工具，用于统计文本文件的行数、词数与字符数，并以 JSON 格式输出。

## 环境要求

- Python 3.8 或更高版本

## 安装步骤

本工具无需安装，直接运行即可。确保 `wordcount.py` 文件在当前工作目录或系统路径中。

## 使用方法

### 基本命令

```bash
python wordcount.py <file_path>
```

读取指定文本文件并输出 JSON 格式的统计结果（`lines`, `words`, `chars`）。

### 示例

统计 `example.txt`：

```bash
python wordcount.py example.txt
```

输出示例：
```json
{"lines": 3, "words": 12, "chars": 67}
```

支持标准输入（管道或重定向）：

```bash
echo -e "hello world\nfoo bar baz" | python wordcount.py
```

输出示例：
```json
{"lines": 2, "words": 5, "chars": 24}
```

## 运行测试

执行自动化测试以验证功能正确性：

```bash
python -m pytest test_wordcount.py -v
```

测试覆盖以下场景：
- 空文本（0 行、0 词、0 字符）
- 单行文本（1 行、若干词、若干字符）
- 多行文本（多行、跨行词计数、含空行）

## 常见问题

**Q：输入非文本文件（如二进制文件）会怎样？**  
A：程序可能抛出 `UnicodeDecodeError`；请确保输入为 UTF-8 编码纯文本文件。

**Q：统计是否包含换行符？**  
A：`chars` 字段包含所有字符，包括换行符（`\n`）；`lines` 按 `\n` 计数，末尾无换行也计为一行（POSIX 兼容行为）。

**Q：词是如何定义的？**  
A：以空白字符（空格、制表符、换行符）分隔的非空字符串序列；不进行标点清洗或大小写归一化。