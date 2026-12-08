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
