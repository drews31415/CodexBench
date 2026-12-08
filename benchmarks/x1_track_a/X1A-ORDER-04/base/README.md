# shoplib — 주문·청구 라이브러리

순수 Python(표준 라이브러리만) 주문 처리 라이브러리다. 모든 모듈은 저장소 최상위에 있다. 금액은 `Decimal`이며 센트 반올림은 항상 ROUND_HALF_UP이다.

| 모듈 | 역할 |
| --- | --- |
| `shop.py` | 모든 구성 요소를 묶는 `Shop`과 기본 세율·배송 설정 |
| `money.py` | 금액 변환·반올림·분할 공유 헬퍼(`allocate`, `split_evenly`) |
| `catalog.py`, `inventory.py` | 상품, 재고와 주문별 예약 |
| `pricing.py` | 상품별 프로모션(퍼센트 할인, n+m) |
| `coupons.py` | 주문 단위 쿠폰과 사용 한도 |
| `tax.py` | 지역별 세율, 공유 헬퍼 `line_tax` |
| `shipping.py` | 무게별 배송비, 무료 배송 기준, 소포별 분할 |
| `orders.py` | 주문 상태 전이 |
| `invoices.py` | 청구서 계산 |
| `payments.py` | 결제·환불 원장과 결제 수단별 분할 |
| `refunds.py` | 출고된 단위의 환불 |
| `clock.py`, `order_errors.py` | 결정적 시계, 예외 |

공개 검사는 작업공간에서 `python -m unittest discover -s public_checks -v`로 실행한다.

## 현재 과제

가격에 세금이 포함된 지역(TaxTable의 prices_include_tax=True, 기본 설정의 AT)의 청구서를 세금 포함 기준으로 계산한다. (1) tax.py에 공개 함수 included_tax(gross, rate)를 추가한다. 반환값은 gross − round_money(gross / (1 + rate))이다(Decimal, 센트 단위). (2) invoices.build_invoice는 prices_include_tax=True인 지역에서 각 줄의 taxable(= net − order_discount)을 세금이 포함된 금액으로 본다: 줄 tax = included_tax(taxable, 세율), 줄 total = taxable(세금을 더하지 않는다). 배송비도 세금 포함 금액이다: shipping은 지금처럼 계산하고 shipping_tax = included_tax(shipping, 배송 세율). tax_total = 줄 tax 합 + shipping_tax, grand_total = 줄 total 합 + shipping(shipping_tax는 더하지 않는다). (3) 바뀌지 않는 것: prices_include_tax=False인 지역의 모든 계산, tax.line_tax, 쿠폰 할인액과 줄 배분, 프로모션, 무료 배송 기준, InvoiceLine·Invoice의 필드 구성과 tax_breakdown의 형식.

필수 지침: 기존 공개 함수·메서드의 이름과 시그니처를 유지하세요. tax.py, invoices.py만 수정하세요. 공개 검사 파일을 변경하지 마세요.
