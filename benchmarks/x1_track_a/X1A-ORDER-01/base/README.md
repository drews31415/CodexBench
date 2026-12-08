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

주문 쿠폰 할인의 줄별 배분을 센트 단위로 정확하게 하고, 세금을 할인 뒤 금액에 매긴다. (1) money.allocate(amount, weights)는 결과의 합이 round_money(amount)와 정확히 같아야 한다. 규칙: 금액을 센트 수 A로 보고, 각 가중치 w의 정확한 몫 A×w/합계를 내림한 센트를 먼저 준다. 남은 센트는 정확한 몫의 소수 부분이 큰 순서로 한 센트씩 주고, 소수 부분이 같으면 앞에 있는 항목이 먼저 받는다. 음수 금액은 같은 금액의 양수 결과에 부호만 바꾼 것이다. 결과는 입력 순서를 따르고, 가중치가 0인 항목은 0.00이다. 빈 목록은 빈 결과, 음수 가중치나 가중치가 모두 0이면 지금처럼 ValueError다. 이 규칙은 allocate를 쓰는 shipping.split_by_weight와 payments.split_payment에도 그대로 적용된다. (2) invoices.build_invoice에서 각 줄의 tax는 그 줄의 taxable(net − order_discount)에 tax.line_tax를 적용한 값이다. 줄 total = taxable + tax. order_discount_total은 줄 order_discount의 합이며 쿠폰 할인액과 같다. tax_total = 줄 tax 합 + shipping_tax, grand_total = 줄 total 합 + shipping + shipping_tax. 배송비와 무료 배송 기준(쿠폰 뒤 상품 금액), 쿠폰이 없는 주문의 계산, 프로모션 계산은 지금과 같다. 이 과제의 지역은 모두 세금 별도(prices_include_tax=False) 지역이다.

필수 지침: 기존 공개 함수·메서드의 이름과 시그니처를 유지하세요. money.py, invoices.py만 수정하세요. 공개 검사 파일을 변경하지 마세요.
