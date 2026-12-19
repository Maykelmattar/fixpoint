extern unsigned input(void);
int main(void) {
    unsigned x = input() % 10, y = 0;
    if (x == 1) y += 100 / (x + 1);
    if (x == 2) y += 100 / (x + 2);
    if (x == 3) y += 100 / (x + 3);
    if (x == 4) y += 100 / (x + 4);
    if (x <= 9) y += 100 / (x + 5);
    y += 100 / (x + 6);
    y += 100 / (x + 7);
    y += 100 / (x + 8);
    y += 100 / (x + 9);
    if (x > 9)
        return 0;
    return y / x;
}
