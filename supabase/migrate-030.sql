-- =====================================================================
-- 변경 030: 컴시간 동기화를 "학생 시간표 화면 그대로 읽기"로 바꾸면서 필요한 읽기 함수
--  · 컴시간 화면에는 선생님 이름이 두 글자(예: 백승)만 보이므로,
--    이미 저장된 선생님 목록(번호·웹 이름·과목)과 최근 수업 기록(반·과목·선생님)을 보고
--    어느 선생님인지 정함
--  · 동기화 토큰으로만 호출 가능 (다른 comci_sync_* 함수와 같음), 쓰기 없음
-- Supabase → SQL Editor 에 전체 붙여 넣고 Run (한 번만)
-- =====================================================================
create or replace function comci_sync_teacher_hints(p_token text) returns jsonb
language plpgsql stable security definer set search_path = public as $$
begin
  perform comci_check_token(p_token);
  return jsonb_build_object(
    'teachers', coalesce((select jsonb_agg(jsonb_build_object('idx', idx, 'web_name', web_name, 'subjects', subjects) order by idx)
                            from comci_teacher), '[]'::jsonb),
    'recent',   coalesce((select jsonb_agg(jsonb_build_object('label', label, 'subject', subject, 'idx', teacher_idx, 'n', n))
                            from (select label, subject, teacher_idx, count(*) n
                                    from comci_slot
                                   where teacher_idx is not null and d >= current_date - 120
                                   group by 1, 2, 3) x), '[]'::jsonb));
end $$;
revoke execute on function comci_sync_teacher_hints(text) from public;
grant  execute on function comci_sync_teacher_hints(text) to anon, authenticated;
