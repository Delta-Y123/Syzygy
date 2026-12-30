"use strict";

/* ============================================================================
   Syzygy VS Code-style Markdown + Offline KaTeX Renderer & Standard Skeleton
   ============================================================================ */
(function (global) {
  const SKELETON_ZH = `**Precise target**

一句话写明本轮研究的核心判定目标、需要覆盖的参数域/量词，或待严格改进的显式常数。

# Topic

**在此填写数学研究课题标题**

## Set Up

在此明确给出全部数学对象、记号、参数域与基本假设（少用含糊自然语言）。支持行内公式 \\(M>0,\\ |a|<M\\) 与独立公式块：

$$
\\begin{gathered}
X \\text{ 为研究对象}, \\qquad \\mathcal{P} = \\{\\lambda \\in \\mathbb{R}^n : \\dots\\}, \\\\
T(r) = \\int_1^r \\frac{n(t)}{t}\\,dt.
\\end{gathered}
$$

## Known Results

1. **基准结论一。** 写出可直接引用的文献定理、精确假设与适用边界。[Ref1, Thm. 1.1]
2. **基准结论二。** 说明已知界限或退化情形结论，并标注来源定位。[Ref2, §2]

## Summary

| 阶段 | 研究对象 / 参数范围 | 目标交付 |
| :--- | :--- | :--- |
| (A) 基线复核 | 特殊情形或退化分支 | 复算已知结论并定位瓶颈环节 |
| (B) 核心目标 | 完整参数域与全部量词 | 严格证明主要定理或构造反例 |

## The Problem

- **(A) 阶段目标。** 明确局部引理、特殊分支或定量下界要求。
- **(B) 完整目标。** 明确待证陈述（含全部量词、例外集、退化分支），也可写作 \`Define A / B / C\` 判定形式。

**停止判定。** 达到 (B) 的完整严格结论时完成本轮研究；仅在更窄参数域成立的估计列为阶段成果。

## References

- [Ref1] 作者，“论文标题”，*期刊 / 预印本* (年份)。[arXiv:xxxx.xxxxx](https://arxiv.org/abs/xxxx.xxxxx)
`;

  const SKELETON_EN = `**Precise target**

State in one precise sentence the core mathematical target, domain/quantifiers to cover, or explicit constant to improve.

# Topic

**Mathematical Research Topic Title**

## Set Up

Define all mathematical objects, notation, parameter domains, and standing assumptions explicitly. Inline math \\(M>0,\\ |a|<M\\) and display equations are rendered live:

$$
\\begin{gathered}
X \\text{ denotes the ambient object}, \\qquad \\mathcal{P} = \\{\\lambda \\in \\mathbb{R}^n : \\dots\\}, \\\\
T(r) = \\int_1^r \\frac{n(t)}{t}\\,dt.
\\end{gathered}
$$

## Known Results

1. **Baseline Theorem.** State known results with exact hypotheses and citations. [Ref1, Thm. 1.1]
2. **Special Cases.** Record known bounds or degenerate branches with source locators. [Ref2, §2]

## Summary

| Stage | Scope / Parameter Range | Deliverable |
| :--- | :--- | :--- |
| (A) Baseline | Special or degenerate branch | Reproduce known bound and locate bottleneck |
| (B) Main Target | Full domain & quantifiers | Rigorous proof or explicit counterexample |

## The Problem

- **(A) Milestone.** Specify local lemmas, baseline reconstruction, or restricted cases.
- **(B) Full Target.** State the exact proposition to prove/disprove (all quantifiers, degenerate branches, and error terms).

**Stop Condition.** Complete the run upon verifying (B); weaker bounds on narrower families count as partial results.

## References

- [Ref1] Authors, "Paper Title," *Journal / Preprint* (Year). [arXiv:xxxx.xxxxx](https://arxiv.org/abs/xxxx.xxxxx)
`;

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function safeUrl(raw) {
    try {
      const u = new URL(String(raw || "").trim());
      if (["http:", "https:"].includes(u.protocol) && !u.username && !u.password) return u.href;
    } catch {}
    return null;
  }

  const MATH_UNICODE_MAP = {
    "α": "\\alpha ", "β": "\\beta ", "γ": "\\gamma ", "δ": "\\delta ", "ε": "\\varepsilon ",
    "ζ": "\\zeta ", "η": "\\eta ", "θ": "\\theta ", "ι": "\\iota ", "κ": "\\kappa ",
    "λ": "\\lambda ", "μ": "\\mu ", "ν": "\\nu ", "ξ": "\\xi ", "π": "\\pi ",
    "ρ": "\\rho ", "σ": "\\sigma ", "τ": "\\tau ", "υ": "\\upsilon ", "φ": "\\phi ",
    "χ": "\\chi ", "ψ": "\\psi ", "ω": "\\omega ",
    "Γ": "\\Gamma ", "Δ": "\\Delta ", "Θ": "\\Theta ", "Λ": "\\Lambda ", "Ξ": "\\Xi ",
    "Π": "\\Pi ", "Σ": "\\Sigma ", "Φ": "\\Phi ", "Ψ": "\\Psi ", "Ω": "\\Omega ",
    "∂": "\\partial ", "∇": "\\nabla ", "∞": "\\infty ", "≤": "\\le ", "≥": "\\ge ",
    "≠": "\\ne ", "∈": "\\in ", "∉": "\\notin ", "⊂": "\\subset ", "⊆": "\\subseteq ",
    "→": "\\to ", "↦": "\\mapsto ", "×": "\\times ", "·": "\\cdot ", "−": "-",
    "±": "\\pm ", "∓": "\\mp ", "≈": "\\approx ", "≡": "\\equiv ", "∀": "\\forall ", "∃": "\\exists ",
    "₀": "_0", "₁": "_1", "₂": "_2", "₃": "_3", "₄": "_4", "₅": "_5", "₆": "_6", "₇": "_7", "₈": "_8", "₉": "_9",
    "²": "^2", "³": "^3",
  };

  function normalizeMathTex(tex) {
    return String(tex || "").replace(/[α-ωΓΔΘΛΞΠΣΦΨΩ∂∇∞≤≥≠∈∉⊂⊆→↦×·−±∓≈≡∀∃₀-₉²³]/g, (ch) => MATH_UNICODE_MAP[ch] || ch);
  }

  function renderMath(tex, displayMode) {
    const clean = normalizeMathTex(tex).trim();
    if (!clean) return "";
    if (global.katex && typeof global.katex.renderToString === "function") {
      try {
        return global.katex.renderToString(clean, {
          displayMode: Boolean(displayMode),
          throwOnError: false,
          strict: "ignore",
          trust: false,
          macros: {
            "\\RR": "\\mathbb{R}",
            "\\CC": "\\mathbb{C}",
            "\\ZZ": "\\mathbb{Z}",
            "\\NN": "\\mathbb{N}",
            "\\PP": "\\mathbb{P}",
          },
        });
      } catch {}
    }
    const cls = displayMode ? "md-math-fallback block" : "md-math-fallback";
    return `<code class="${cls}">${escapeHtml(clean)}</code>`;
  }

  function sanitizeCorrupt(text) {
    const raw = String(text || "");
    if (!/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffd]/.test(raw)) return raw;
    return raw
      .replace(/\x1b\[\?\]/g, "\uE001")
      .replace(/\ufffd+/g, "\uE002")
      .replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/g, "");
  }

  function restoreCorruptPills(html) {
    if (!html.includes("\uE001") && !html.includes("\uE002")) return html;
    const en = global.SyzygyI18n && global.SyzygyI18n.lang === "en";
    const fTitle = en
      ? "Historical upstream model emitted a corrupted control placeholder (\\u001b[?]). Future runs automatically intercept and regenerate."
      : "该历史记录生成时上游模型输出了损坏的控制符占位（\\u001b[?]）；后续运行已自动拦截并重新生成。";
    const fLabel = en ? "⟨missing formula⟩" : "⟨公式占位缺失⟩";
    const cLabel = en ? "⟨corrupt char⟩" : "⟨字符缺失⟩";
    return html
      .replace(/\uE001/g, `<span class="corrupt-placeholder" title="${escapeHtml(fTitle)}">${fLabel}</span>`)
      .replace(/\uE002/g, `<span class="corrupt-placeholder" title="${escapeHtml(fTitle)}">${cLabel}</span>`);
  }

  function renderInline(text) {
    const tokens = [];
    const hold = (html) => {
      const idx = tokens.length;
      tokens.push(html);
      return `\u0000T${idx}\u0000`;
    };

    let s = sanitizeCorrupt(text);

    // 1. Protect inline code spans first
    s = s.replace(/`([^`\n]+)`/g, (_, code) => hold(`<code>${escapeHtml(code)}</code>`));

    // 2. Protect inline display-style math $$...$$ if written on one line
    s = s.replace(/\$\$(.+?)\$\$/g, (_, tex) => hold(`<span class="md-math-inline-block">${renderMath(tex, true)}</span>`));

    // 3. Protect \( ... \) and \[ ... \]
    s = s.replace(/\\\[([\s\S]+?)\\\]/g, (_, tex) => hold(`<div class="md-math-block">${renderMath(tex, true)}</div>`));
    s = s.replace(/\\\(([\s\S]+?)\\\)/g, (_, tex) => hold(renderMath(tex, false)));

    // 4. Protect $ ... $ (non-greedy, avoid \$ and empty $$)
    s = s.replace(/(^|[^\\])\$(?!\$)([^\n$]+?)(?<!\\)\$/g, (_, pre, tex) => pre + hold(renderMath(tex, false)));

    // 5. Escape remaining HTML
    s = escapeHtml(s);

    // 6. Links [label](url)
    s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, label, url) => {
      const href = safeUrl(url);
      if (!href) return escapeHtml(label);
      return `<a href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer">${label}</a>`;
    });

    // 7. Bold, italic, strikethrough
    s = s.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
    s = s.replace(/__(.+?)__/g, "<strong>$1</strong>");
    s = s.replace(/~~(.+?)~~/g, "<del>$1</del>");
    s = s.replace(/(^|[^\w*])\*([^*\n]+?)\*(?!\*)/g, "$1<em>$2</em>");

    // 8. Restore protected tokens
    s = s.replace(/\u0000T(\d+)\u0000/g, (_, idx) => tokens[Number(idx)] || "");
    return restoreCorruptPills(s);
  }

  function isTableSep(line) {
    return /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$/.test(line);
  }

  function splitTableRow(line) {
    let trimmed = line.trim();
    if (trimmed.startsWith("|")) trimmed = trimmed.slice(1);
    if (trimmed.endsWith("|")) trimmed = trimmed.slice(0, -1);
    return trimmed.split("|").map((c) => c.trim());
  }

  function renderMarkdown(source) {
    const raw = sanitizeCorrupt(source).replace(/\r\n?/g, "\n");
    if (!raw.trim()) {
      const en = global.SyzygyI18n && global.SyzygyI18n.lang === "en";
      return `<p class="md-empty-hint">${en ? "No content yet. Edit or import a Markdown task book on the left." : "暂无内容，请在左侧编辑或导入 Markdown 任务书。"}</p>`;
    }

    const lines = raw.split("\n");
    const out = [];
    let i = 0;

    while (i < lines.length) {
      const line = lines[i];

      // Blank line
      if (!line.trim()) {
        i += 1;
        continue;
      }

      // Fenced code block ```
      const fence = /^```([A-Za-z0-9_+-]*)\s*$/.exec(line.trim());
      if (fence) {
        const lang = fence[1] || "";
        const codeLines = [];
        i += 1;
        while (i < lines.length && !/^```\s*$/.test(lines[i].trim())) {
          codeLines.push(lines[i]);
          i += 1;
        }
        if (i < lines.length) i += 1;
        out.push(`<pre class="md-code-block"${lang ? ` data-lang="${escapeHtml(lang)}"` : ""}><code>${escapeHtml(codeLines.join("\n"))}</code></pre>`);
        continue;
      }

      // Display math block $$ ... $$ or \[ ... \]
      if (/^\s*\$\$/.test(line)) {
        const trimmed = line.trim();
        if (trimmed.length > 4 && trimmed.endsWith("$$")) {
          out.push(`<div class="md-math-block">${renderMath(trimmed.slice(2, -2), true)}</div>`);
          i += 1;
          continue;
        }
        const mathLines = [];
        const firstRest = trimmed.slice(2).trim();
        if (firstRest) mathLines.push(firstRest);
        i += 1;
        while (i < lines.length && !/\$\$\s*$/.test(lines[i].trim())) {
          mathLines.push(lines[i]);
          i += 1;
        }
        if (i < lines.length) {
          const tail = lines[i].trim().slice(0, -2).trim();
          if (tail) mathLines.push(tail);
          i += 1;
        }
        out.push(`<div class="md-math-block">${renderMath(mathLines.join("\n"), true)}</div>`);
        continue;
      }

      if (/^\s*\\\[/.test(line)) {
        const trimmed = line.trim();
        if (trimmed.endsWith("\\]") && trimmed.length > 4) {
          out.push(`<div class="md-math-block">${renderMath(trimmed.slice(2, -2), true)}</div>`);
          i += 1;
          continue;
        }
        const mathLines = [];
        const firstRest = trimmed.slice(2).trim();
        if (firstRest) mathLines.push(firstRest);
        i += 1;
        while (i < lines.length && !/\\\]\s*$/.test(lines[i].trim())) {
          mathLines.push(lines[i]);
          i += 1;
        }
        if (i < lines.length) {
          const tail = lines[i].trim().slice(0, -2).trim();
          if (tail) mathLines.push(tail);
          i += 1;
        }
        out.push(`<div class="md-math-block">${renderMath(mathLines.join("\n"), true)}</div>`);
        continue;
      }

      // Headings
      const heading = /^(#{1,4})\s+(.+?)\s*#*$/.exec(line.trim());
      if (heading) {
        const lvl = heading[1].length;
        out.push(`<h${lvl} class="md-h${lvl}">${renderInline(heading[2])}</h${lvl}>`);
        i += 1;
        continue;
      }

      // Horizontal rule
      if (/^\s*(?:---+|\*\*\*+|___+)\s*$/.test(line)) {
        out.push("<hr class=\"md-hr\">");
        i += 1;
        continue;
      }

      // GFM Table
      if (line.includes("|") && i + 1 < lines.length && isTableSep(lines[i + 1])) {
        const headers = splitTableRow(line);
        const aligns = splitTableRow(lines[i + 1]).map((cell) => {
          if (cell.startsWith(":") && cell.endsWith(":")) return "center";
          if (cell.endsWith(":")) return "right";
          return "left";
        });
        i += 2;
        const rows = [];
        while (i < lines.length && lines[i].trim() && lines[i].includes("|")) {
          rows.push(splitTableRow(lines[i]));
          i += 1;
        }
        const ths = headers.map((h, idx) => `<th style="text-align:${aligns[idx] || "left"}">${renderInline(h)}</th>`).join("");
        const trs = rows.map((r) => "<tr>" + headers.map((_, idx) => `<td style="text-align:${aligns[idx] || "left"}">${renderInline(r[idx] || "")}</td>`).join("") + "</tr>").join("");
        out.push(`<div class="md-table-wrap"><table class="md-table"><thead><tr>${ths}</tr></thead><tbody>${trs}</tbody></table></div>`);
        continue;
      }

      // Blockquote
      if (/^\s*>\s?/.test(line)) {
        const quoteLines = [];
        while (i < lines.length && /^\s*>\s?/.test(lines[i])) {
          quoteLines.push(lines[i].replace(/^\s*>\s?/, ""));
          i += 1;
        }
        out.push(`<blockquote class="md-quote">${renderMarkdown(quoteLines.join("\n"))}</blockquote>`);
        continue;
      }

      // Unordered list
      if (/^\s*[-*+]\s+/.test(line)) {
        const items = [];
        while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])) {
          let buf = [lines[i].replace(/^\s*[-*+]\s+/, "")];
          i += 1;
          while (i < lines.length && /^\s{2,}/.test(lines[i]) && !/^\s*[-*+]\s+/.test(lines[i])) {
            buf.push(lines[i].trim());
            i += 1;
          }
          items.push(renderListItem(buf));
        }
        out.push(`<ul class="md-list">${items.join("")}</ul>`);
        continue;
      }

      // Ordered list
      if (/^\s*\d+\.\s+/.test(line)) {
        const items = [];
        while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
          let buf = [lines[i].replace(/^\s*\d+\.\s+/, "")];
          i += 1;
          while (i < lines.length && (lines[i].trim() === "" ? (i + 1 < lines.length && /^\s{2,}/.test(lines[i + 1])) : (/^\s{2,}/.test(lines[i]) && !/^\s*\d+\.\s+/.test(lines[i])))) {
            buf.push(lines[i].trim());
            i += 1;
          }
          items.push(renderListItem(buf));
        }
        out.push(`<ol class="md-list">${items.join("")}</ol>`);
        continue;
      }

      // Paragraph (accumulate lines until blank line or block starter)
      const para = [line];
      i += 1;
      while (
        i < lines.length &&
        lines[i].trim() &&
        !/^(#{1,4}\s+|```|\$\$|\\\[|\s*>\s?|\s*[-*+]\s+|\s*\d+\.\s+|---+|\*\*\*+)/.test(lines[i]) &&
        !(lines[i].includes("|") && i + 1 < lines.length && isTableSep(lines[i + 1]))
      ) {
        para.push(lines[i]);
        i += 1;
      }
      out.push(`<p class="md-p">${renderMathText(para.join(" "))}</p>`);
    }

    return out.join("\n");
  }

  function renderListItem(bufLines) {
    const joined = bufLines.join("\n");
    if (joined.includes("$$") || joined.includes("\\[")) {
      return `<li>${renderMarkdown(joined)}</li>`;
    }
    return `<li>${renderInline(bufLines.join(" "))}</li>`;
  }

  function autoWrapBareLatex(text) {
    const raw = sanitizeCorrupt(text);
    if (!raw || /\\\(|\\\[|\$/.test(raw)) return raw;
    if (!/\\[A-Za-z]+|[A-Za-z]_[A-Za-z0-9{]/.test(raw)) return raw;
    // Wrap contiguous ASCII + LaTeX math spans surrounded by CJK prose or punctuation,
    // leaving Chinese prose untouched while allowing KaTeX to render legacy raw targets cleanly.
    return raw.replace(
      /([A-Za-z0-9α-ωΓΔΘΛΞΠΣΦΨΩ∂∇∞≤≥≠∈∉⊂⊆→↦×·−±∓_|^=<>+\-*/()[\]{},.:;'\s\\]*(?:\\[A-Za-z]+|[A-Za-z]_[A-Za-z0-9{α-ωΓΔΘΛΞΠΣΦΨΩ])[A-Za-z0-9α-ωΓΔΘΛΞΠΣΦΨΩ∂∇∞≤≥≠∈∉⊂⊆→↦×·−±∓_|^=<>+\-*/()[\]{},.:;'\s\\]*)/g,
      (seg) => {
        const leading = seg.match(/^\s*/)[0];
        const trailing = seg.match(/\s*$/)[0];
        const core = seg.trim();
        if (!core || core.endsWith("\\") || core.includes("\uE001") || core.includes("\uE002")) return seg;
        return leading + "\\(" + core + "\\)" + trailing;
      }
    );
  }

  function renderMathText(text) {
    return renderInline(autoWrapBareLatex(text));
  }

  global.SyzygyMarkdown = {
    render: renderMarkdown,
    renderInline,
    renderMathText,
    skeleton(lang) {
      return lang === "en" ? SKELETON_EN : SKELETON_ZH;
    },
  };
})(window);
