**Precise target**

判定 Heisenberg 幂零流形上指定的一阶联络能否延续到二阶和三阶，确定三阶可解时能否构造具有该一阶项的精确平坦联络族，并完成低秩分类。

# Topic

**微分几何｜Heisenberg 幂零流形上的平坦联络形变**

## Set Up

设 \(M\) 是紧致三维 Heisenberg 幂零流形，有全局余标架 \(\alpha,\beta,\gamma\) 满足

$$
d\alpha=d\beta=0,\qquad d\gamma=\alpha\wedge\beta.
$$

固定整数 \(r\ge1\) 及 \(A,B\in M_r(\mathbb C)\)。在平凡复向量丛 \(M\times\mathbb C^r\) 上，考虑以平凡联络 \(d\) 为背景的形变

$$
\nabla_\varepsilon=d+\mathcal A_\varepsilon,\qquad
\mathcal A_\varepsilon=
\varepsilon(A\alpha+B\beta)+\varepsilon^2\eta_2
+\varepsilon^3\eta_3+\cdots.
$$

每个 \(\eta_j\) 均可为任意光滑的矩阵值一形式，在 \(M\) 上全局定义。曲率为

$$
\mathcal F_\varepsilon=d\mathcal A_\varepsilon+
\mathcal A_\varepsilon\wedge\mathcal A_\varepsilon.
$$

矩阵值形式的楔积按形式的楔积和系数矩阵的乘积定义，交换子记为 \([P,Q]=PQ-QP\)。曲率为 \(O(\varepsilon^k)\) 表示所有低于 \(k\) 次的 Taylor 系数在整个 \(M\) 上恒为零。精确平坦族是在 \(\varepsilon=0\) 的一个邻域内实际定义的光滑联络族，且曲率恒为零。

## Known Results

1. **de Rham 上同调。** 本题允许直接使用以下基，不要求重证。它们可由 Nomizu 定理把上同调计算归约到左不变微分形式。 [Nom54]

   $$
   H^1_{\mathrm{dR}}(M;\mathbb C)=
   \operatorname{span}_{\mathbb C}\{[\alpha],[\beta]\},\qquad
   H^2_{\mathrm{dR}}(M;\mathbb C)=
   \operatorname{span}_{\mathbb C}\{[\alpha\wedge\gamma],[\beta\wedge\gamma]\}.
   $$

2. **形变背景。** [MPPS17] 给出平坦联络与 Maurer–Cartan 方程的背景。此题的可解性针对上述指定的一阶项和任意光滑修正。

## Summary

| 阶段 | 要判定的对象 | 交付结果 |
| --- | --- | --- |
| (A) 二阶 | 任意 \(r,A,B\) | \(O(\varepsilon^3)\) 平坦性的判定 |
| (B1) 三阶与精确延续 | 任意 \(r,A,B\) | \(O(\varepsilon^4)\) 的充要条件及精确平坦族的存在性 |
| (B2) 低秩分类 | \(r=2\) 与所有 \(r\ge1\) | 秩二分类及可延续的最小非交换实例 |

## The Problem

- **(A) 二阶可解性。** 判定是否对任意 \(A,B\) 都存在 \(\eta_2\) 使曲率为 \(O(\varepsilon^3)\)。证明结论并给出可核查的构造或阻碍。
- **(B1) 三阶与精确平坦性。** 给出存在 \(\eta_2,\eta_3\) 使曲率为 \(O(\varepsilon^4)\) 的充要条件。必要性证明须处理所有已经通过二阶方程的光滑 \(\eta_2\)。在充要条件成立时，判定是否存在具有指定一阶项的精确平坦联络族，并给出相应证明。
- **(B2) 低秩。** 当 \(r=2\) 时完整描述可通过三阶条件的 \(A,B\)。在所有 \(r\ge1\) 中找出允许 \([A,B]\ne0\) 的最小秩，给出明确矩阵实例，并证明所有更低秩均无法实现。

**停止判定。** 全部阶段均完成。三阶条件须证明两个方向，且须说明改变二阶修正对判据的影响。若断言精确平坦族存在，须给出实际联络族并直接核对曲率；若断言存在障碍，须证明适用的范围覆盖题设允许的任意光滑修正。

## Reference

- [Nom54] K. Nomizu, “On the cohomology of compact homogeneous spaces of nilpotent Lie groups,” *Annals of Mathematics* (2) 59(3) (1954), 531–538. [DOI](https://doi.org/10.2307/1969716)
- [MPPS17] D. A. Măcinic, Ş. Papadima, C. R. Popescu, A. I. Suciu, “Flat connections and resonance varieties: from rank one to higher ranks,” *Transactions of the American Mathematical Society* 369(2) (2017), 1309–1343. [DOI](https://doi.org/10.1090/tran/6799) · [arXiv:1312.1439](https://arxiv.org/abs/1312.1439)
