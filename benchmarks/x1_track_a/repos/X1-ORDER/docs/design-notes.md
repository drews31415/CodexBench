# 설계 메모

- 금액 분할은 `money.allocate` 한 곳에서 한다. 청구서의 쿠폰 배분, 배송비의 소포별 분할(`shipping.split_by_weight`), 결제 수단별 분할(`payments.split_payment`)이 모두 이 함수를 쓴다.
- 세금 계산은 `tax.line_tax` 하나로 한다. 상품 줄과 배송비가 같은 함수를 쓴다.
- 재고 불변식: 모든 SKU에서 `available == on_hand - reserved`, `available >= 0`.
- 결제 원장의 잔액(청구 - 환불)은 음수가 될 수 없다.
- `Shop.quote`는 아무것도 기록하지 않는다(쿠폰 사용, 재고 예약 모두 없음).
