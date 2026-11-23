**Precise target**

分类给定的临界点 \(P_\lambda\) 在全部 \(0<\lambda<2\) 上的局部性质，并判定它何时是全局最小点。

# Topic

**非凸优化：Hessian 退化时如何判定临界点的性质？**

## Set Up

对 \(\lambda\in(0,2)\)，定义 \(F_\lambda:\mathbb R^2\to\mathbb R\) 和待考察点

$$
F_\lambda(x,y)=(x^2-1)^2+(y^2-1)^2+\lambda(xy-1)^2,\qquad
a_\lambda=\sqrt{\frac{2-\lambda}{2+\lambda}},\qquad
P_\lambda=(a_\lambda,-a_\lambda).
$$

在本题中，若某点的每个邻域都含有函数值严格高于及严格低于该点的点，则称该点为鞍点。全局最小性以整个 \(\mathbb R^2\) 为比较域。

## Known Results

在 \(C^2\) 函数的临界点处，Hessian 正定可推出严格局部极小，不定可推出鞍点。Hessian 半正定且奇异时，需要分析临界点附近的实际函数值。

## Summary

| 阶段 | 要覆盖的对象 | 交付结果 |
| --- | --- | --- |
| (A) 一阶与二阶判定 | 全部 \(0<\lambda<2\) | 临界点验证、Hessian 及其惯性随参数的变化 |
| (B) 完整分类 | 全部参数，含退化点 | 局部类型与全局最小性 |

## The Problem

- **(A) 临界点与 Hessian。** 证明 \(P_\lambda\) 对每个允许的 \(\lambda\) 都是临界点。精确计算 Hessian，找出使 Hessian 奇异的全部参数。
- **(B) 局部与全局分类。** 确定 \(P_\lambda\) 何时是严格局部极小点、何时是鞍点。逐一处理阶段 (A) 得到的退化参数。对局部极小情形进一步判定 \(P_\lambda\) 是否全局最优。

**停止判定。** 给出覆盖整个开区间的参数分类及证明。退化情形须给出足以判断局部类型的严格邻域估计或显式曲线比较。全局最小性的结论须有全域下界及取等验证，或给出函数值严格更低的点。

## Reference

可直接使用上文的二阶导数判别法。
