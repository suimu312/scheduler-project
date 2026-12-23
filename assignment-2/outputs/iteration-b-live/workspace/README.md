# 命令行文本统计工具

一个轻量级命令行工具，用于统计文本文件的行数、词数与字符数，并以 JSON 格式输出。

## 环境要求

- Python 3.7 或更高版本

## 安装步骤

本工具无需安装，直接运行即可。确保 `wordcount.py` 文件在当前工作目录或系统路径中。

## 使用方法

### 基本命令

```bash
python wordcount.py <file_path>
```

对指定文本文件执行统计，输出 JSON 格式结果，字段包括：
- `lines`: 行数（含空行）
- `words`: 词数（以空白字符分割的非空字符串个数）
- `chars`: 字符数（含空白字符）

### 示例

统计 `sample.txt` 文件：

```bash
python wordcount.py sample.txt
```

输出示例：
```json
{"lines": 3, "words": 12, "chars": 67}
```

统计标准输入（管道或重定向）：

```bash
echo "Hello world" | python wordcount.py
```

或：
```bash
cat input.txt | python wordcount.py
```

> ⚠️ 注意：当未提供文件路径且无标准输入数据时，程序将报错并退出。

## 运行测试

执行全部自动化测试：

```bash
python -m pytest test_wordcount.py -v
```

或使用内置 unittest：

```bash
python -m unittest test_wordcount.py -v
```

测试覆盖以下三种情况：
- 空文本（0 行、0 词、0 字符）
- 单行文本（1 行、若干词、若干字符）
- 多行文本（多行、跨行词计数、含空行）

## 常见问题

**Q：为什么词数统计不按标点分割？**  
A：本工具遵循 Unix `wc` 的默认行为，以空白字符（空格、制表符、换行符）为分隔符，标点符号属于词的一部分。

**Q：中文文本是否支持？**  
A：支持。字符数统计包含所有 Unicode 字符，词数按空白分隔，因此中文需以空格分词才计入多个词；否则整段中文视为一个“词”。

**Q：能否输出其他格式（如 CSV）？**  
A：当前仅支持 JSON 输出。如需扩展格式，请参考 `wordcount.py` 中 `main()` 函数的输出逻辑并自行修改。