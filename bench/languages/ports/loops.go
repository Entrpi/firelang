package main

import "math/rand"

func loops(u int32) int32 {
	r := rand.Int31n(10000)
	var a [10000]int32
	for i := range a {
		for j := int32(0); j < 10000; j++ {
			a[i] += j % u
		}
		a[i] += r
	}
	return a[r]
}

func main() {
	u := int32(number(3))
	bench(func() int { return int(loops(u)) }, func(r int) int { return r })
}
