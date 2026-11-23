**Precise target**

完整描述四源点与五源点两族表示的态射、同构与不可分解性，并说明秩数据能区分哪些对象以及五子空间问题如何包含任意矩阵对的同时相似。

# Topic

**表示论｜四子空间与五子空间的矩阵分类**

## Set Up

所有向量空间均在 \(\mathbb C\) 上。固定整数 \(n\ge1\)。考虑四个源点 \(s_1,\ldots,s_4\) 分别经一支箭头指向同一个终点 \(t\) 的箭图。每个源点的空间为 \(\mathbb C^n\)，终点的空间为 \(\mathbb C^n\oplus\mathbb C^n\)。对 \(A\in M_n(\mathbb C)\)，在四支箭头上依次取线性映射

$$
v\longmapsto(v,0),\qquad
v\longmapsto(0,v),\qquad
v\longmapsto(v,v),\qquad
v\longmapsto(v,Av).
$$

记这个表示为 \(M(A)\)。增加第五个源点 \(s_5\)，空间也是 \(\mathbb C^n\)，并在新箭头上取 \(v\mapsto(v,Bv)\)，其中 \(B\in M_n(\mathbb C)\)，所得表示记为 \(N(A,B)\)。

表示 \(V\to V'\) 的态射由各顶点的线性映射 \(T_v:V(v)\to V'(v)\) 组成，并满足

$$
T_t\circ V(s_i\to t)=V'(s_i\to t)\circ T_{s_i}
$$

对每条箭头成立。同构要求每个 \(T_v\) 可逆，顶点标签固定。不可分解性指无法分解成两个非零箭图表示的直和，允许在完整的箭图表示范畴中取直和因子。秩数据是各结构映射的秩，包含顶点恒等映射的秩。

## Known Results

1. **Jordan 标准形。** 每个复方阵都相似于 Jordan 块的直和，块的集合按重数唯一。可直接使用这一结论。 [HJ13]
2. **矩阵分类背景。** [Dro80] 讨论了驯型与野型矩阵问题。本题通过显式箭图构造比较表示同构与矩阵对的同时相似。

## Summary

| 阶段 | 表示族 | 交付结果 |
| --- | --- | --- |
| (A) 四源点 | \(M(A)\) | Hom、同构充要条件及直和分解 |
| (B) 五源点 | \(N(A,B)\) | Hom、同构充要条件及不可分解判据 |
| (C) 分类信息 | 两族及其秩数据 | 秩的区分能力与任意矩阵对的编码 |

## The Problem

- **(A) 四源点。** 从各箭头的交换条件完整描述 \(\operatorname{Hom}(M(A),M(A'))\)，并给出同构的充要条件。判定该族中哪些表示不可分解，并描述一般的 \(M(A)\) 如何分解为不可分解表示。
- **(B) 五源点。** 完整描述 \(\operatorname{Hom}(N(A,B),N(A',B'))\) 和同构条件。给出用 \(\operatorname{End}(N(A,B))\) 判定不可分解性的充要条件。构造一个不可分解表示，其自同态代数严格包含标量自同态，并验证这两项性质。
- **(C) 秩与同时相似。** 比较各族在固定 \(n\) 下的全部结构映射秩。给出秩数据无法区分的非同构例子。解释任意大小相同的矩阵对如何编码为五个带标签的子空间，并证明两个编码等价当且仅当原矩阵对同时相似。五子空间的等价以保持各标签的同一个环境空间线性同构为准。

**停止判定。** 交付两族的全部态射描述及同构充要条件、四源点的分解、五源点的不可分解性判据与实例，以及秩数据和同时相似的结论。须证明给出的态射描述既涵盖全部交换族，又确实产生合法态射。

## Reference

- [HJ13] R. A. Horn, C. R. Johnson, *Matrix Analysis*, 2nd ed., Cambridge University Press, Cambridge, 2013. [DOI](https://doi.org/10.1017/CBO9781139020411)
- [Dro80] Ju. A. Drozd, “Tame and wild matrix problems,” in V. Dlab and P. Gabriel (eds.), *Representation Theory II*, Lecture Notes in Mathematics 832, Springer, Berlin, 1980, pp. 242–258. [DOI](https://doi.org/10.1007/BFb0088467)
