"""安全读取 ZIP 中的多文件 LaTeX 工程；只读文本，不编译或执行。"""
from __future__ import annotations

import hashlib
import io
import posixpath
import re
import stat
from pathlib import PurePosixPath
from zipfile import BadZipFile, ZipFile

MAX_ARCHIVE_BYTES = 10 * 1024 * 1024
MAX_PROJECT_FILES = 256
MAX_SOURCE_CHARS = 600000
MAX_INCLUDE_DEPTH = 32
MAX_COMPRESSION_RATIO = 100
MAX_UNCOMPRESSED_BYTES = 64 * 1024 * 1024
_DOCUMENT = re.compile(r'\\begin\s*\{document\}')
_INCLUDE = re.compile(r'\\(input|include|subfile)\s*\{([^{}]+)\}')
_UNSUPPORTED_INCLUDE = re.compile(r'\\(?:input|include|subfile)\b(?!\s*\{)')


def _member_path(name):
    """把 ZIP 条目限制为唯一、普通的 POSIX 相对路径。"""
    if (not isinstance(name, str) or not name or name.startswith(('/', '\\'))
            or any(char in name for char in ('\\', ':')) or any(ord(char) < 32 for char in name)):
        raise ValueError('LaTeX 工程含不安全的文件路径。')
    parts = name.split('/')
    if any(part in ('', '.', '..') for part in parts):
        raise ValueError('LaTeX 工程含不安全的文件路径。')
    return PurePosixPath(name).as_posix()


def _decode(data, path):
    try:
        text = data.decode('utf-8-sig')
    except UnicodeDecodeError as exc:
        raise ValueError(f'LaTeX 引用文件必须使用 UTF-8 编码：{path}') from exc
    if any(ord(char) < 32 and char not in '\r\n\t\f' for char in text):
        raise ValueError(f'LaTeX 引用文件含二进制或控制字符：{path}')
    return text


def _without_comments(text):
    """删除未转义百分号后的注释，同时保留换行与引用行号。"""
    result = []
    for line in text.replace('\r\n', '\n').replace('\r', '\n').splitlines(keepends=True):
        cut = len(line)
        for match in re.finditer('%', line):
            slashes = len(line[:match.start()]) - len(line[:match.start()].rstrip('\\'))
            if slashes % 2 == 0:
                cut = match.start()
                if line.endswith('\n'):
                    cut += 1
                break
        result.append(line[:cut] if cut == len(line) else line[:match.start()] + ('\n' if line.endswith('\n') else ''))
    return ''.join(result)


def _read_archive(content):
    if not isinstance(content, bytes) or not content:
        raise ValueError('LaTeX 工程 ZIP 内容为空或类型错误。')
    if len(content) > MAX_ARCHIVE_BYTES:
        raise ValueError('LaTeX 工程 ZIP 超过 10 MiB 限制。')
    try:
        bundle = ZipFile(io.BytesIO(content))
    except BadZipFile as exc:
        raise ValueError('LaTeX 工程不是有效的 ZIP 文件。') from exc
    with bundle:
        files = {}
        uncompressed = 0
        for info in bundle.infolist():
            if info.is_dir():
                continue
            name = _member_path(info.filename)
            if len(files) >= MAX_PROJECT_FILES:
                raise ValueError(f'LaTeX 工程最多包含 {MAX_PROJECT_FILES} 个文件。')
            if name.casefold() in files:
                raise ValueError('LaTeX 工程含重复或大小写冲突的文件路径。')
            mode = info.external_attr >> 16
            if (info.flag_bits & 1 or stat.S_ISLNK(mode)
                    or info.external_attr & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400)):
                raise ValueError('LaTeX 工程不得包含加密条目、链接或重解析点。')
            if info.file_size and (not info.compress_size or info.file_size / info.compress_size > MAX_COMPRESSION_RATIO):
                raise ValueError('LaTeX 工程的压缩比异常，拒绝读取。')
            uncompressed += info.file_size
            if uncompressed > MAX_UNCOMPRESSED_BYTES:
                raise ValueError('LaTeX 工程解压后总大小超过 64 MiB 限制。')
            files[name.casefold()] = (name, info, bundle.read(info))
        decoded = {}
        for folded, (name, info, data) in files.items():
            if name.lower().endswith('.tex'):
                if len(data) > MAX_SOURCE_CHARS:
                    raise ValueError('LaTeX 工程的单个源文件过大。')
                decoded[folded] = (name, data, _decode(data, name))
        if sum(len(item[2]) for item in decoded.values()) > MAX_SOURCE_CHARS:
            raise ValueError(f'LaTeX 工程源文本超过 {MAX_SOURCE_CHARS} 字符限制。')
        return files, decoded


def resolve_include(parent, reference):
    """把引用限制在工程内，并返回规范化的 POSIX 相对路径。"""
    reference = reference.strip()
    if (not reference or any(char in reference for char in '\\:')
            or any(ord(char) < 32 for char in reference)):
        raise ValueError('LaTeX 引用路径无效。')
    target = posixpath.normpath(posixpath.join(posixpath.dirname(parent), reference))
    if target.startswith('../') or target in ('..', '.') or target.startswith('/'):
        raise ValueError('LaTeX 引用不得指向工程包外。')
    if not PurePosixPath(target).suffix:
        target += '.tex'
    return _member_path(target)


def load_latex_project(filename: str, content: bytes) -> dict:
    """读取一个 ZIP 工程，返回主文件、实际引用源文件与有向引用关系。"""
    if (not isinstance(filename, str) or PurePosixPath(filename).suffix.lower() != '.zip'
            or filename != PurePosixPath(filename).name or any(char in filename for char in '/\\:')):
        raise ValueError('多文件 LaTeX 工程须为普通文件名的 .zip 文件。')
    try:
        members, decoded = _read_archive(content)
    except BadZipFile as exc:
        raise ValueError('LaTeX 工程 ZIP 内容损坏或无法完整读取。') from exc
    candidates = [item[0] for folded, item in decoded.items() if _DOCUMENT.search(item[2])]
    root_candidates = [name for name in candidates if '/' not in name]
    candidates = root_candidates or candidates
    if len(candidates) != 1:
        raise ValueError('LaTeX 工程必须恰有一个含 document 环境的主 .tex 文件。')
    main = candidates[0]
    sources, includes, stack = [], [], []
    included = set()
    total_chars = 0

    def visit(path):
        nonlocal total_chars
        folded = path.casefold()
        if folded in stack:
            raise ValueError('LaTeX 工程存在循环引用。')
        if len(stack) > MAX_INCLUDE_DEPTH:
            raise ValueError('LaTeX 工程引用深度超过 32 层。')
        if folded not in decoded:
            if folded not in members:
                raise ValueError(f'LaTeX 引用文件不存在：{path}')
            name, info, data = members[folded]
            if len(data) > MAX_SOURCE_CHARS:
                raise ValueError('LaTeX 工程的单个引用文件过大。')
            decoded[folded] = (name, data, _decode(data, name))
        name, data, text = decoded[folded]
        if folded not in included:
            total_chars += len(text)
            if total_chars > MAX_SOURCE_CHARS:
                raise ValueError('LaTeX 工程引用文本过长。')
            included.add(folded)
            sources.append({'path': name, 'text': text, 'sha256': hashlib.sha256(data).hexdigest()})
        stack.append(folded)
        body = _without_comments(text)
        if _UNSUPPORTED_INCLUDE.search(body):
            raise ValueError('LaTeX 工程含不支持的无花括号或动态引用；为避免漏读，已拒绝导入。')
        for match in _INCLUDE.finditer(body):
            command, reference = match.groups()
            target = resolve_include(name, reference)
            includes.append({'parent': name, 'target': target, 'command': command})
            visit(target)
        stack.pop()

    visit(main)
    return {'main': main, 'sources': sources, 'includes': includes, 'warnings': []}
