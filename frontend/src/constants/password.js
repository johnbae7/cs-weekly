// 비밀번호 규칙 안내(화면용). 판정은 서버(backend/app/core/password_policy.py)가 한다.
// 규칙이 바뀌면 두 곳을 함께 고친다. 흔한 비밀번호·이름 포함 여부는 서버만 검사한다.
export const PASSWORD_MIN = 10;

const SEQUENCES = ["abcdefghijklmnopqrstuvwxyz", "0123456789", "qwertyuiop", "asdfghjkl", "zxcvbnm"];

function hasRun(value) {
  if (/(.)\1{3,}/.test(value)) return true;
  const lower = value.toLowerCase();
  return SEQUENCES.some((seq) =>
    [seq, [...seq].reverse().join("")].some((s) => {
      for (let i = 0; i + 4 <= s.length; i += 1) if (lower.includes(s.slice(i, i + 4))) return true;
      return false;
    }),
  );
}

export function passwordChecks(password) {
  const kinds = [/[A-Za-z]/, /\d/, /[^A-Za-z0-9\s]/].filter((re) => re.test(password)).length;
  return [
    { label: `${PASSWORD_MIN}자 이상`, ok: password.length >= PASSWORD_MIN },
    { label: "영문·숫자·특수문자 중 2종류 이상", ok: kinds >= 2 },
    { label: "같은 문자 반복, 1234·abcd 같은 연속 없음", ok: password.length > 0 && !hasRun(password) },
  ];
}
