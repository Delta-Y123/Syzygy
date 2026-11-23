**Precise target**

给出 Fermat 型局部超曲面环为 \(F\)-纯的充要条件，覆盖全部允许的 \((n,d,p)\)，并明确化简 \(n=d\) 时的判定。

# Topic

**正特征代数几何：Fermat 超曲面何时 F-纯？**

## Set Up

设 \(n,d\) 为不小于 \(2\) 的整数，\(p>d\) 为素数。记

$$
S=\mathbb F_p[x_1,\ldots,x_n],\qquad
\mathfrak m=(x_1,\ldots,x_n),\qquad
f=x_1^d+\cdots+x_n^d,\qquad
R=(S/(f))_{\mathfrak m/(f)}.
$$

\(\mathbb F_p\) 是含 \(p\) 个元素的域，\(R\) 是超曲面在原点的局部环。记 \(F_*R\) 为沿 Frobenius 限制标量得到的 \(R\)-模，即 \(a\cdot F_*b=F_*(a^p b)\)。\(R\) 为 \(F\)-纯，指映射 \(R\to F_*R,\ r\mapsto F_*(r^p)\) 与任意 \(R\)-模张量后仍为单射。

## Known Results

**Fedder 判据的超曲面情形 [Fed83]。** 在本题的记号下，

$$
R\text{ 为 }F\text{-纯}
\quad\Longleftrightarrow\quad
f^{p-1}\notin (x_1^p,\ldots,x_n^p)\subset S.
$$

可直接引用这一判据。

## Summary

| 阶段 | 参数范围 | 交付结果 |
| --- | --- | --- |
| (A) 一般判定 | \(n,d\ge 2\)，\(p>d\) 为素数 | 只依赖 \((n,d,p)\) 的可计算充要条件 |
| (B) 变量数等于次数 | \(n=d\ge 2\)，\(p>d\) 为素数 | 化简后的参数条件及证明 |

## The Problem

- **(A) 证明充要条件。** 将判据中的多项式理想归属转化为明确的整数参数条件。证明条件成立时确有非零系数的单项式落在理想之外，条件失效时所有非零项均属于该理想。
- **(B) 化简 \(n=d\) 的答案。** 给出此时对 \(p,d\) 的直接判定，说明它如何从一般条件推出。

**停止判定。** 一般条件的两个方向以及 \(n=d\) 的化简都得到证明。论证须说明模 \(p\) 下的系数为何满足所用的非消失结论，并覆盖判定中的等号情形。

## Reference

- [Fed83] R. Fedder, *F-purity and rational singularity*, Transactions of the American Mathematical Society 278(2), 461–480, 1983. [DOI](https://doi.org/10.1090/S0002-9947-1983-0701505-0)
