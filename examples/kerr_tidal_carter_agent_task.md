**Precise target**

判定 [AKNT15] 的四维真空畸变 Kerr 族中，哪些轴正则的有限外部潮汐方向允许背景 Carter 张量在视界外的某个非空开集上一阶延续。拟证结论是允许的方向集合恰为 \(\{\mathbf 0\}\)。

# Topic

**轴对称外部潮汐下 Kerr 的 Carter 张量能否一阶延续？**

## Set Up

### 背景与潮汐参数

$$
\begin{gathered}
M>0,\qquad |a|<M,\qquad
\sigma=\sqrt{M^2-a^2},\qquad r_+=M+\sigma,\\
\mathcal B_{\mathrm{ext}}
=\left\{(b_\ell)_{\ell\ge 1}\in\mathbb R^{(\mathbb N_{>0})}:
    \sum_{j\ge 0}b_{2j+1}=0\right\},\\
m=\sigma,\qquad \alpha=-\frac{a}{M+\sigma},\qquad
c_0=0,\qquad c_\ell=\varepsilon b_\ell\quad(\ell\ge 1).
\end{gathered}
$$

\(\mathbb R^{(\mathbb N_{>0})}\) 表示有限支撑实数列。\(M,a\) 是零阶 Kerr 的质量与比角动量，包含 \(a=0\)。取 [AKNT15] 的有量纲时间 \(t=\mathcal T\)，设 \(x=(r-M)/\sigma\)、\(y=\cos\theta\)。参数微分时固定 \(m,\alpha\)、坐标 \(q=(t,r,\theta,\phi)\) 与对应的正则动量 \(p\)。原文取 \(0<\alpha<1\)。反转 \(\phi\) 给出另一旋转方向，\(\alpha=0\) 取度量公式的光滑极限。

定义局部坐标域
$$
\mathcal E_{M,a}=
\{r>r_+,\ 0<\theta<\pi,\ r^2-2Mr+a^2\cos^2\theta\ne0\}.
$$
每个非空的视界外开集都包含 \(\mathcal E_{M,a}\) 内的开片。以下使用度量在这些开片上关于 \(\varepsilon=0\) 的局部展开。

### 四维度量

以下是 [AKNT15, §2, 式 (1)–(3)] 用本题记号写出的度量。令 \(P_j\) 为 Legendre 多项式，并设
$$
R=\sqrt{x^2+y^2-1},\qquad L_j=R^jP_j(xy/R).
$$
$$
\begin{aligned}
U &= \sum_{\ell\ge1} c_\ell L_\ell,\\
V &= \sum_{j,k\ge1}\frac{jk\,c_jc_k}{j+k}
       \bigl(L_j L_k-R^2 L_{j-1}L_{k-1}\bigr) \\
  &\quad+\sum_{\ell\ge1}c_\ell
       \sum_{k=0}^{\ell-1}\bigl[(-1)^{\ell-k+1}(x+y)-x+y\bigr]L_k,\\
u &= -\alpha\exp\!\left(2(x-y)\sum_{\ell\ge1}c_\ell\sum_{k=0}^{\ell-1}L_k\right),\\
v &= \alpha\exp\!\left(2(x+y)\sum_{\ell\ge1}c_\ell\sum_{k=0}^{\ell-1}(-1)^{\ell-k}L_k\right).
\end{aligned}
$$
$$
\begin{aligned}
\mathcal A &= (x^2-1)(1+uv)^2-(1-y^2)(v-u)^2,\\
\mathcal B &= [x+1+(x-1)uv]^2+[(1+y)u+(1-y)v]^2,\\
\mathcal C &= (x^2-1)(1+uv)[v-u-y(u+v)]\\
           &\quad +(1-y^2)(v-u)[1+uv+x(1-uv)],\\
\omega &= 2m e^{-2U}\frac{\mathcal C}{\mathcal A}
        -\frac{4m\alpha}{1-\alpha^2}\exp\!\left(-2\sum_{j\ge0}c_{2j}\right).
\end{aligned}
$$
$$
\begin{aligned}
g_\varepsilon &=
   -e^{2U}\frac{\mathcal A}{\mathcal B}(dt-\omega\,d\phi)^2
   +\frac{m^2\mathcal B e^{-2U+2V}}{(1-\alpha^2)^2}
          \left(\frac{dx^2}{x^2-1}+\frac{dy^2}{1-y^2}\right)\\
 &\quad +m^2 e^{-2U}\frac{\mathcal B}{\mathcal A}(x^2-1)(1-y^2)\,d\phi^2 .
\end{aligned}
$$

### Hamiltonian 与背景 Carter 量

取度量符号 \((-+++)\) 及正则泊松括号
$$
\{F,G\}=\sum_{\mu=0}^3
  \left(\frac{\partial F}{\partial q^\mu}\frac{\partial G}{\partial p_\mu}
        -\frac{\partial F}{\partial p_\mu}\frac{\partial G}{\partial q^\mu}\right).
$$
$$
\begin{gathered}
H_\varepsilon=\tfrac12 g_\varepsilon^{\mu\nu}p_\mu p_\nu,\qquad
H_0=H_\varepsilon|_0,\qquad
h_{\alpha\beta}=\left.\partial_\varepsilon (g_\varepsilon)_{\alpha\beta}\right|_0,\\
H_1=\left.\partial_\varepsilon H_\varepsilon\right|_0
   =-\tfrac12 g_0^{\mu\alpha}h_{\alpha\beta}g_0^{\beta\nu}p_\mu p_\nu,\\
Q_0=p_\theta^2+\cot^2\theta\,p_\phi^2
      -a^2\cos^2\theta\bigl(p_t^2+2H_0\bigr).
\end{gathered}
$$

## Known Results

1. **真空潮汐族。** \(g_\varepsilon\) 在其正则区域内满足 \(\operatorname{Ric}(g_\varepsilon)=0\)。\(g_0\) 是 Boyer–Lindquist 坐标下的 Kerr 度量。轴的无锥奇性条件是 \(\sum_{j\ge0}c_{2j+1}=0\)，纯四极公式见式 (15)。[AKNT15, §2]
2. **Carter 守恒恒等式。** \(\{Q_0,H_0\}=0\) 在整个余切丛上成立。一般地，二次型 \(K^{\mu\nu}p_\mu p_\nu\) 是测地流的守恒量当且仅当降指标后的张量满足 \(\nabla_{(\lambda}K_{\mu\nu)}=0\)。[Car68] [FKK17]
3. **精确可分离性。** [Bri10] 在所研究的定常轴对称真空分支中给出兼容二阶 Killing 张量的四类可分离坐标结构。[PK18] 给出保留 Kerr 型可分离性的度量族构造。
4. **一阶可分离形变。** [VYS11] 在其近 Kerr 度量参数化及 Killing 张量假设下，导出存在一阶 Carter 型积分的条件。

## Summary

| 外部潮汐方向 | 要判定的范围 | 目标 |
| --- | --- | --- |
| \(\mathbf b=\mathbf 0\) | 全部 \(M>0,\ \lvert a\rvert<M\) | \(Q_1=0\) 给出延续 |
| 纯四极，\(b_2\ne0\) 且其余 \(b_\ell=0\) | 全部 \(M>0,\ \lvert a\rvert<M\) | 阶段 (A) |
| 任意非零 \(\mathbf b\in\mathcal B_{\mathrm{ext}}\) | 全部 \(M>0,\ \lvert a\rvert<M\) | 阶段 (B)，完成分类 |

## The Problem

**Define A :=** 一个参数组 \(A=(M,a,\mathbf b)\)，其中 \(M>0\)、\(|a|<M\)、\(\mathbf b\in\mathcal B_{\mathrm{ext}}\)。

**Define B :=** 存在非空开集 \(\Omega\subset\mathcal E_{M,a}\) 和光滑对称逆变二阶张量 \(K_1\in\Gamma^\infty(\Omega,\operatorname{Sym}^2 T\Omega)\)，使 \(Q_1(q,p)=K_1^{\mu\nu}(q)p_\mu p_\nu\) 满足
$$
\{Q_1,H_0\}+\{Q_0,H_1\}=0
\qquad\text{在 }T^*\Omega\text{ 上恒等成立。}
$$
\(K_1\) 的十个独立分量均可任意光滑地依赖 \(t,r,\theta,\phi\)。恒等式须对 \(\Omega\) 中每个基点的全部动量成立。

**Define C :=** \(\mathbf b=\mathbf 0\)，即 \(b_\ell=0\) 对所有 \(\ell\ge1\) 成立。

**Prove: every A satisfying B is C.**
$$
\forall A=(M,a,\mathbf b),\qquad B(A)\ \Longrightarrow\ C(A).
$$

- **(A) 纯四极。** 对任意 \(M>0,\ |a|<M\) 和非零纯四极方向，证明 \(B(A)\) 不成立。
- **(B) 有限多极。** 对任意 \(A\) 证明上述蕴含。

**停止判定。** 满足以下任一条件即完成主任务。

1. 交付覆盖全部 \(A\) 的解析证明。若约化方程或限制候选形式，须证明所用的必要条件适用于 \(B\) 允许的每个局部光滑修正。
2. 交付一个明确的反例 \(B(A)\land\neg C(A)\)。给出 \(M,a,\mathbf b\)、非空开集 \(\Omega\) 及 \(K_1\)，逐式核对其一阶泊松恒等式。

纯四极的解析证明可单独交付为阶段成果。使用符号计算时，给出可复核的精确恒等式和它们在证明中的作用。

## Reference

- [AKNT15] S. Abdolrahimi, J. Kunz, P. Nedkova, C. Tzounis, *Properties of the Distorted Kerr Black Hole*. [arXiv:1509.01665v2 全文](https://arxiv.org/html/1509.01665v2)
- [Car68] B. Carter, *Hamilton–Jacobi and Schrödinger Separable Solutions of Einstein’s Equations*, Commun. Math. Phys. 10 (1968), 280–310. [DOI](https://doi.org/10.1007/BF03399503)
- [FKK17] V. P. Frolov, P. Krtouš, D. Kubizňák, *Black holes, hidden symmetries, and complete integrability*. [arXiv:1705.05482v3](https://arxiv.org/html/1705.05482v3)
- [Bri10] J. Brink, *Spacetime Encodings III: Second Order Killing Tensors*. [arXiv:0911.1589](https://arxiv.org/abs/0911.1589)
- [PK18] G. O. Papadopoulos, K. D. Kokkotas, *Preserving Kerr symmetries in deformed spacetimes*. [arXiv:1807.08594](https://arxiv.org/abs/1807.08594)
- [VYS11] S. Vigeland, N. Yunes, L. C. Stein, *Bumpy Black Holes in Alternate Theories of Gravity*. [arXiv:1102.3706](https://arxiv.org/abs/1102.3706)
