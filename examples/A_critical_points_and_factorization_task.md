**Precise target**

完整分类标量模型在弱耦合时的临界点及其 Morse 指数，并判定向量模型在 \(r\ge n\) 时是否存在非全局局部极小点以及非全局临界点是否都有负曲率方向。

# Topic

**非凸优化｜弱耦合临界点分类与向量因子化的优化景观**

## Set Up

固定整数 \(n\ge2\)。对 \(x\in\mathbb R^n\) 与 \(\lambda>0\)，定义

$$
F_{\lambda,n}(x)=
\sum_{i=1}^{n}(x_i^2-1)^2
+\lambda\sum_{1\le i<j\le n}(x_ix_j-1)^2.
$$

公式也定义了 \(\lambda=0\) 的模型。临界点由 \(\nabla F_{\lambda,n}=0\) 定义。非退化临界点的 Morse 指数为 Hessian 的负特征值个数，按重数计。极小点按实际点计数。全局最小值以整个 \(\mathbb R^n\) 为比较域。

向量模型的变量为 \(U\in\mathbb R^{n\times r}\)，第 \(i\) 行为 \(u_i^\top\)，其中 \(u_i\in\mathbb R^r\)。定义

$$
\Phi_{\lambda,n,r}(U)=
\sum_{i=1}^{n}(\|u_i\|^2-1)^2
+\lambda\sum_{1\le i<j\le n}(\langle u_i,u_j\rangle-1)^2.
$$

向量模型的临界性和 Hessian 均相对于全部 \(nr\) 个实变量。Hessian 严格负方向指存在 \(\Delta\in\mathbb R^{n\times r}\) 使 \(D^2\Phi_{\lambda,n,r}(U)[\Delta,\Delta]<0\)。

## Known Results

1. **隐函数定理。** 若光滑方程 \(G(x,\lambda)=0\) 在一个解处对 \(x\) 的导数可逆，则该解附近存在局部唯一的光滑解支。可直接使用定理。 [Lee13]
2. **低秩因子化背景。** [LZT19] 研究了若干矩阵优化问题在因子化变量中的临界点与负曲率。使用该文中的结论时，须核对它的假设在当前模型中的适用性。

## Summary

| 阶段 | 参数与范围 | 交付结果 |
| --- | --- | --- |
| (A1) 标量临界点 | 每个固定 \(n\ge2\)，充分小的 \(\lambda>0\) | 临界点总数、每个 Morse 指数的计数及穷尽性证明 |
| (A2) 标量极小点 | 同 (A1) | 局部、全局及非全局的局部极小点计数 |
| (B) 向量模型 | \(n\ge2,\ r\ge n,\ \lambda>0\) | 两项存在性判定及涵盖秩亏情形的证明 |

## The Problem

- **(A1) 完整计数。** 证明对每个固定的 \(n\)，存在 \(\varepsilon_n>0\)，使得对所有 \(0<\lambda<\varepsilon_n\)，所有临界点均非退化。给出总数以及每个 \(k=0,\ldots,n\) 对应的 Morse 指数计数。证明分类已涵盖整个 \(\mathbb R^n\)。
- **(A2) 极小点计数。** 在同一参数范围内给出局部极小点、全局极小点和非全局局部极小点的数目，并确定全部全局极小点。
- **(B) 判定向量模型。** 对 \(r\ge n\) 及任意 \(\lambda>0\)，判定是否存在非全局局部极小点，以及每个非全局临界点是否都存在 Hessian 严格负方向。论证须覆盖满行秩与秩亏的 \(U\)。

**停止判定。** 交付覆盖两个模型及各自参数范围的完整论证。标量计数须同时证明所列临界点确实存在以及其余位置没有临界点。向量部分若判定非全局局部极小点存在，须给出实例及极小性证明，否则须对全部允许的 \(U\) 证明排除。对于负方向的全称判定，须给出证明，或展示 Hessian 半正定的非全局临界点作为反例。

## Reference

- [Lee13] J. M. Lee, *Introduction to Smooth Manifolds*, 2nd ed., Graduate Texts in Mathematics 218, Springer, New York, 2013. [DOI](https://doi.org/10.1007/978-1-4419-9982-5)
- [LZT19] Q. Li, Z. Zhu, G. Tang, “The non-convex geometry of low-rank matrix optimization,” *Information and Inference: A Journal of the IMA* 8(1) (2019), 51–96. [DOI](https://doi.org/10.1093/imaiai/iay003) · [arXiv:1611.03060](https://arxiv.org/abs/1611.03060)
