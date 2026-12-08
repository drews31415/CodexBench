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

쿠폰 사용을 결제(pay)가 아니라 주문 확정(place) 시점에 잡아, 결제 전 주문도 사용 한도에 들어가게 한다. (1) OrderService.place는 쿠폰이 있으면 지금처럼 검증한 뒤 그 주문의 쿠폰 사용을 기록한다. 재고 예약이 실패하면(OutOfStock) 쿠폰 사용도 남기지 않고 주문은 draft 그대로다. 쿠폰 검증이 실패하면(InvalidCoupon) 재고도 예약하지 않는다. (2) OrderService.pay는 사용을 새로 기록하지 않는다. (3) placed 주문을 cancel하면 그 주문의 쿠폰 사용이 해제된다. (4) 그 결과 CouponBook.validate의 max_uses·max_uses_per_customer 한도와 uses·uses_by 집계는 결제 전(placed) 주문의 사용까지 센다. 예: max_uses=1인 쿠폰은 첫 주문이 placed인 동안 다른 주문의 place를 InvalidCoupon으로 막고, 첫 주문을 취소하면 다시 쓸 수 있다. (5) CouponBook.record_use도 한도를 스스로 지킨다: 기록하면 max_uses나 그 고객의 max_uses_per_customer를 넘게 되는 경우 InvalidCoupon을 내고 아무것도 기록하지 않는다(같은 주문 ID로 두 번 기록하면 지금처럼 InvalidCoupon). (6) 바뀌지 않는 것: Shop.quote와 CouponBook.validate는 아무것도 기록하지 않는다. 만료·최소 금액 검사, 할인액 계산, 재고 예약·해제, 다른 상태 전이는 지금과 같다.

필수 지침: 기존 공개 함수·메서드의 이름과 시그니처를 유지하세요. coupons.py, orders.py만 수정하세요. 공개 검사 파일을 변경하지 마세요.
