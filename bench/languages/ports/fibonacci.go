package main

func fibonacci(n int32) int32 {
	if n < 2 {
		return n
	}
	return fibonacci(n-1) + fibonacci(n-2)
}

func main() {
	n := int32(number(3))
	bench(func() int { return int(fibonacci(n)) }, func(r int) int { return r })
}
