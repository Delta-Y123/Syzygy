**Precise target**

对每个素数 \(p>3\) 和每一阶 \(e\ge1\)，精确计算 \(x^3+y^4\) 的 Frobenius 理想归属阈值 \(\nu_e\)，并按 \(p\bmod 12\) 完整确定其归一化极限及与 \(7/12\) 的差。

# Topic

**正特征代数几何｜二元对角超曲面的 Frobenius 阶与 F-纯阈值**

## Set Up

设 \(p>3\) 为素数，\(S=\mathbb F_p[x,y]\)，\(f=x^3+y^4\)。对整数 \(e\ge1\)，记

$$
q=p^e,\qquad
I_e=(x^q,y^q)\subset S,\qquad
\nu_e=\max\{N\in\mathbb Z_{\ge0}:f^N\notin I_e\}.
$$

理想归属及系数计算均在 \(\mathbb F_p\) 中进行。待求的归一化极限记为

$$
c_p=\lim_{e\to\infty}\frac{\nu_e}{p^e}.
$$

## Known Results

1. **Lucas 定理。** 设非负整数 \(N=\sum_i N_ip^i\)、\(a=\sum_i a_ip^i\) 是 \(p\) 进制展开，则

   $$
   \binom{N}{a}\equiv\prod_i\binom{N_i}{a_i}\pmod p,
   $$

   其中 \(a_i>N_i\) 时相应二项式系数为零。本题可直接使用此定理。 [Luc78]
2. **对角超曲面背景。** [Her15] 研究了对角多项式的 \(F\)-纯阈值。下文要求从题设的幂展开和系数出发导出每一阶的结果。

## Summary

| 阶段 | 参数范围 | 交付结果 |
| --- | --- | --- |
| (A) 有限阶精确计算 | 全部素数 \(p>3\) 与整数 \(e\ge1\) | \(\nu_e\) 的公式、达到该值的单项式证据及上界 |
| (B1) 归一化极限 | \(p\bmod12\) 的全部可能剩余类 | 极限存在及相应的精确值 |
| (B2) 阈值差 | 同 (B1) | \(7/12-c_p\) 及等号成立的条件 |

## The Problem

- **(A) 证明每一阶的公式。** 展开 \(f^N\)，将是否存在留在 \(I_e\) 之外的非零项转化为明确的指数和系数条件。由此求出适用于每个 \(e\) 的精确公式，分别证明可达性与最优性。
- **(B1) 求极限并分类。** 证明 \(\nu_e/p^e\) 收敛。对 \(p\equiv1,5,7,11\pmod{12}\) 逐类给出 \(c_p\)。
- **(B2) 比较 \(7/12\)。** 判定何时取等、何时严格低于 \(7/12\)，并给出全部情况下的精确差值。

**停止判定。** 提交覆盖所有 \(p,e\) 的公式及证明，并给出极限和差值的完整分类。可达性证明须核对所用单项式的系数模 \(p\) 非零，上界证明须排除所有更大的 \(N\)。有限次数值计算或单独引用已知的阈值公式只可作为阶段材料。

## Reference

- [Luc78] É. Lucas, “Théorie des fonctions numériques simplement périodiques,” *American Journal of Mathematics* 1(2) (1878), 184–196. [DOI](https://doi.org/10.2307/2369308)
- [Her15] D. J. Hernández, “\(F\)-invariants of diagonal hypersurfaces,” *Proceedings of the American Mathematical Society* 143(1) (2015), 87–104. [DOI](https://doi.org/10.1090/S0002-9939-2014-12260-X) · [arXiv:1112.2425](https://arxiv.org/abs/1112.2425)
