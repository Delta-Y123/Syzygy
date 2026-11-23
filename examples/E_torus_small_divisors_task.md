**Precise target**

判定二维环面上常系数向量场的上同调方程何时对所有零平均光滑右端可解，给出 Sobolev 估计、无分布解的反例，以及光滑值域的拓扑性质和商空间的维数判定。

# Topic

**动力系统与分析｜环面上同调方程的小除数与全局可解性**

## Set Up

设 \(\mathbb T^2=(\mathbb R/2\pi\mathbb Z)^2\)，\(\alpha\in\mathbb R\setminus\mathbb Q\)。考虑

$$
X_\alpha u=f,\qquad X_\alpha=\partial_x+\alpha\partial_y.
$$

记 \(C^\infty_0(\mathbb T^2)\) 为零平均的复值光滑函数空间，平均值采用归一化 Lebesgue 测度。记 \(\mathcal D'(\mathbb T^2)\) 为分布空间。题中的实值反例须排除一切分布解。

称 \(\alpha\) 满足 Diophantine 条件，如果存在 \(C>0\) 和 \(\tau\ge0\)，使得

$$
|m+\alpha n|\ge C(1+|m|+|n|)^{-\tau}
\qquad\text{对所有 }(m,n)\in\mathbb Z^2\setminus\{(0,0)\}.
$$

Fourier 频率记为 \(k=(m,n)\)，Fourier 系数采用基函数 \(e^{i(mx+ny)}\) 与归一化测度。对 \(s\in\mathbb R\)，取 Sobolev 范数

$$
\|g\|_{H^s}^2=
\sum_{(m,n)\in\mathbb Z^2}(1+m^2+n^2)^s\,|\widehat g(m,n)|^2.
$$

闭性与稠密性均相对于 \(C^\infty_0(\mathbb T^2)\) 的标准 Fréchet 拓扑，商空间按代数向量空间理解。

## Known Results

1. **环面 Fourier 系数。** 光滑函数的 Fourier 系数快速衰减，快速衰减的系数列定义光滑函数。分布的 Fourier 系数至多按某个固定多项式增长，多项式增长的系数列定义分布。可直接使用这些刻画。 [GW72]
2. **Fréchet 逼近。** 光滑函数的 Fourier 截断在所有 \(C^j\) 半范数下收敛，可由上述快速衰减推出。

## Summary

| 阶段 | 要判定的对象 | 交付结果 |
| --- | --- | --- |
| (A) Diophantine 情形 | 每个零平均光滑 \(f\) | 光滑解的存在性与 Sobolev 估计 |
| (B1) 非 Diophantine 情形 | 一个实值零平均光滑 \(f\) | 无分布解的构造和证明 |
| (B2) 值域 | 全部无理 \(\alpha\) | 稠密性、闭性与非 Diophantine 时的代数余维 |

## The Problem

- **(A) 证明充分性并估计。** 在 Diophantine 条件下，证明每个 \(f\in C^\infty_0(\mathbb T^2)\) 都有零平均光滑解。给出 \(H^s\) 范数估计，明确右端所需的正则性与 \(\tau\) 的关系。
- **(B1) 证明必要性。** 对每个不满足该条件的无理 \(\alpha\)，构造实值 \(f\in C^\infty_0(\mathbb T^2)\)，使 \(X_\alpha u=f\) 在 \(\mathcal D'(\mathbb T^2)\) 中无解。验证所选频率存在、所构造的右端光滑，以及任何候选分布解都违反 Fourier 系数的增长限制。结合 (A) 完成等价性证明。
- **(B2) 判定值域。** 对两种算术情形分别判定 \(X_\alpha(C^\infty)\) 在 \(C^\infty_0\) 中是否稠密、是否闭。说明为什么每个零平均三角多项式都可作为右端精确求解。非 Diophantine 时，判定 \(C^\infty_0/X_\alpha(C^\infty)\) 是否可能只有有限维，并证明结论。

**停止判定。** 提交全局光滑可解性的等价定理、带明确正则性损失的估计、实值无分布解反例及值域与商空间结论。形式 Fourier 解须验证相应的系数增长或衰减条件。余维判定须有独立证明。

## Reference

- [GW72] S. J. Greenfield, N. R. Wallach, “Global hypoellipticity and Liouville numbers,” *Proceedings of the American Mathematical Society* 31(1) (1972), 112–114. [DOI](https://doi.org/10.1090/S0002-9939-1972-0296508-5)
