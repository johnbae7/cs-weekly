export default function Brand({ className = "" }) {
  return (
    <span className={`brand ${className}`}>
      <span className="brand-mark" aria-hidden="true">CS</span>
      CS처리 위클리
    </span>
  );
}
