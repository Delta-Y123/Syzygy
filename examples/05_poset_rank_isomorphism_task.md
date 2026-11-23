**Precise target**

比较参数族 \(M_\lambda\) 的秩不变量，并给出标签固定时 \(M_\lambda\cong M_\mu\) 的充要条件。

# Topic

**表示论与拓扑数据分析：结构映射的秩能否判定同构？**

## Set Up

设 \(P=\{a_1,a_2,a_3,a_4,b\}\) 是有限偏序集，唯一的严格可比关系为 \(a_i<b\)，其中 \(i=1,2,3,4\)。

对 \(\lambda\in\mathbb R\setminus\{0,1\}\)，定义实向量空间表示 \(M_\lambda\)，令

$$
M_\lambda(a_i)=\mathbb R,\qquad
M_\lambda(b)=\mathbb R^2 .
$$

按 \(i=1,2,3,4\) 的顺序，结构映射 \(M_\lambda(a_i\le b)\) 分别把 \(1\) 送到

$$
e_1,\qquad e_2,\qquad e_1+e_2,\qquad e_1+\lambda e_2 ,
$$

其中 \(e_1,e_2\) 是 \(\mathbb R^2\) 的标准基。秩不变量是每个可比对 \(u\le v\) 所对应结构映射的秩，包括 \(u=v\) 时的恒等映射秩。

## Known Results

两个表示在固定标签下的同构，是一族可逆线性映射 \(\phi_v:M_\lambda(v)\to M_\mu(v)\)，使每条边满足

$$
\phi_b\circ M_\lambda(a_i\le b)
=M_\mu(a_i\le b)\circ\phi_{a_i}\qquad(i=1,2,3,4).
$$

## Summary

| 阶段 | 比较对象 | 交付结果 |
| --- | --- | --- |
| (A) 秩 | 全部可比对 \(u\le v\) | 秩不变量对参数的依赖 |
| (B) 同构 | 全部允许的 \((\lambda,\mu)\) | 标签固定时的充要条件 |

## The Problem

- **(A) 比较秩不变量。** 计算各结构映射的秩，判定哪些参数给出相同的秩不变量。
- **(B) 完整同构判定。** 保持 \(a_i,b\) 的标签固定。对任意允许的 \(\lambda,\mu\)，判定是否存在满足全部交换条件的同构，并与阶段 (A) 比较。

**停止判定。** 完成秩的比较及同构充要条件的证明。允许同构时给出满足所有交换条件的映射，不允许时给出排除所有可逆映射族的论证。

## Reference

所需的结构映射、秩不变量和同构条件均已在题面给出。
