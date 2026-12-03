# 论文工程

[论文正文 PDF](论文终稿/build/main.pdf)包含 2026 年 11 月 19 日的第 1、2 章正文和 11 月 24 日补入的第 4 章实验方法。主入口为 [main.tex](论文终稿/main.tex)，第四章正文保存在 [chapter04-experiments.tex](论文终稿/chapter04-experiments.tex)，由主入口读入。该入口同时读入 [refs_sorted.tex](论文终稿/refs_sorted.tex)，原始文献清单在 [refs_all.tex](论文终稿/refs_all.tex)，配图在 `figs/`。文献使用手工排序的数字条目。更新 PDF 时，在终稿目录运行 `xelatex -no-shell-escape -output-directory=build main.tex` 至交叉引用稳定，通常需要两至三遍。

[论文大纲 PDF](论文终稿/build/outline.pdf)为独立审阅版。[大纲入口](论文终稿/outline.tex)读入 [outline-content.tex](论文终稿/outline-content.tex)。第 2、3 章采用用户 11 月 23 日提供的完整大纲，第 4 章采用同日确认的实验方法大纲；其他章节沿用已有版本。完整章节规划以此独立大纲为准。修改后在终稿目录运行两至三遍 `xelatex -no-shell-escape -output-directory=build outline.tex`。

11 月 19 日之前的分章源文件和 BibLaTeX 文献库已退出当前编译入口。覆盖前的源文件和两份 PDF 保存在 `论文终稿/build/before_20261119/`。[历史论文资料](history/README.md)保留更早的 LaTeX、Word、章节源稿及历史导出。
