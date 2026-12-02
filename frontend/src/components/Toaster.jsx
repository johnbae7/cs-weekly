// 짧은 알림을 화면 아래 가운데에 잠깐 보여 준다(3초). 화면 읽기 도구에도 알린다(role=status).
import { useEffect, useState } from "react";
import { onToast } from "../toast.js";

const SHOW_MS = 3000;

export default function Toaster() {
  const [items, setItems] = useState([]);
  useEffect(
    () =>
      onToast((item) => {
        setItems((list) => [...list.slice(-2), item]); // 한 번에 3개까지만
        setTimeout(() => setItems((list) => list.filter((i) => i.id !== item.id)), SHOW_MS);
      }),
    [],
  );
  return (
    <div className="toaster" role="status" aria-live="polite">
      {items.map((i) => (
        <div key={i.id} className={`toast toast-${i.tone}`}>{i.message}</div>
      ))}
    </div>
  );
}
