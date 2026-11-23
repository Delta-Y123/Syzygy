**Precise target**

分别判定两个环面 Hamiltonian 族能否把同一个背景二次守恒量延续到二阶。两个族的判定及证明均为最终交付。

# Topic

**几何动力系统：相同的一阶扰动会有不同的二阶可积性吗？**

## Set Up

设 \(\mathbb T^2=(\mathbb R/2\pi\mathbb Z)^2\)，角坐标为 \(x,y\)，余切动量为 \(p_x,p_y\)。令

$$
H_0=\tfrac12(p_x^2+p_y^2),\qquad
f(x,y)=\cos x+\cos y,\qquad
Q_0=p_x^2 .
$$

对充分小的实数 \(\varepsilon\)（例如 \(|\varepsilon|<1/2\)），考虑两个精确的 Hamiltonian 族

$$
H_\varepsilon^A=(1+\varepsilon f)H_0,\qquad
H_\varepsilon^B=\frac{H_0}{1-\varepsilon f}.
$$

采用正则泊松括号

$$
\{F,G\}=\sum_{z\in\{x,y\}}
\left(\partial_z F\,\partial_{p_z}G-\partial_{p_z}F\,\partial_z G\right).
$$

对 \(X\in\{A,B\}\)，允许分别选取

$$
Q_\varepsilon^X=Q_0+\varepsilon Q_1^X+\varepsilon^2 Q_2^X,\qquad
Q_j^X=u_j^X(x,y)p_x^2+v_j^X(x,y)p_xp_y+w_j^X(x,y)p_y^2 ,
\qquad j=1,2 .
$$

所有系数均可以是 \(\mathbb T^2\) 上任意光滑的实函数，亦即对 \(x,y\) 分别 \(2\pi\) 周期。二阶延续要求

$$
\{Q_\varepsilon^X,H_\varepsilon^X\}=O(\varepsilon^3)\qquad(\varepsilon\to0).
$$

这里要求等式左侧的零阶、一阶和二阶 Taylor 系数在整个 \(T^*\mathbb T^2\) 上恒为零，涵盖每个基点及全部动量。

## Known Results

\(\{Q_0,H_0\}=0\)，因为两者都只依赖动量。可使用泊松括号的双线性与 Hamilton 方程。

## Summary

| 阶段 | 要判定的对象 | 交付结果 |
| --- | --- | --- |
| (A) 一阶准备 | 两个 Hamiltonian 族的 Taylor 展开 | 写出一阶、二阶方程并说明两族一阶方程的关系 |
| (B1) 族 \(A\) | \(H_\varepsilon^A\) | 二阶延续的判定与证明 |
| (B2) 族 \(B\) | \(H_\varepsilon^B\) | 二阶延续的判定与证明 |

## The Problem

- **(A) 建立方程。** 分别展开 \(H_\varepsilon^A,H_\varepsilon^B\) 至二阶，推出 \(Q_1^X,Q_2^X\) 须满足的方程，比较两族的一阶条件。
- **(B1) 判定族 \(A\)。** 判断是否存在满足题设的 \(Q_1^A,Q_2^A\)，给出完整证明。
- **(B2) 判定族 \(B\)。** 判断是否存在满足题设的 \(Q_1^B,Q_2^B\)，给出完整证明。

**停止判定。** 对两个族均给出明确的存在性判定，并提交一份覆盖两族的完整论证。存在时给出显式 \(Q_1^X,Q_2^X\) 并回代核对，或给出可展开到所需阶数的精确守恒量。不存在时，证明须覆盖全部允许的一阶修正和光滑周期二阶修正。只完成一族，或仅排除预设的有限函数空间，均属于阶段成果。

## Reference

所需的 Hamiltonian、泊松括号与二阶延续条件均已在题面给出。
