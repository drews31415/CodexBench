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

부분 환불을 누적 기준으로 계산하고 주문 상태에 반영한다. (1) RefundService.refund_line에서 한 청구서 줄(line)의 '누적 환불 기준액'은 round_money(line.total × 누적 환불 수량 / line.quantity)이다. 이번 환불액은 (이번 환불 후 누적 수량의 기준액) − (이번 환불 전 누적 수량의 기준액)이다. 그래서 한 줄의 모든 단위를 몇 번에 나눠 환불해도 그 줄 환불액의 합은 line.total과 정확히 같다. (2) 환불할 수 있는 주문 상태는 shipped와 partially_refunded이다(그 밖의 상태는 지금처럼 RefundError). 환불이 끝나면 청구서의 모든 줄의 모든 단위가 환불된 경우 주문 상태는 refunded, 아니면 partially_refunded가 된다. 환불할 때마다 OrderService의 상태 전이 규칙을 거쳐 Order.history에 (새 상태, 시각) 한 항목을 추가한다(partially_refunded가 이어져도 환불마다 추가). refunded 주문은 더 환불할 수 없다. (3) 그 밖의 규칙은 지금과 같다: 줄의 구매 수량을 넘는 환불은 RefundError, 환불액은 결제 원장(PaymentLedger.refund)에 기록, restock=True이면 재입고, 다른 주문 상태 전이(place, pay, ship, cancel)는 변하지 않는다.

필수 지침: 기존 공개 함수·메서드의 이름과 시그니처를 유지하세요. refunds.py, orders.py만 수정하세요. 공개 검사 파일을 변경하지 마세요.
