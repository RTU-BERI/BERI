import {useEffect, useState} from 'react';

export function ReservationCountdown({end}: {end: string}) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  const seconds = Math.max(0, Math.ceil((Date.parse(end) - now) / 1000));
  return <p className="reservation-countdown">{seconds
    ? <>Осталось: {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')} по часам устройства</>
    : 'Срок истёк по часам устройства. Статус подтверждает сервер.'}</p>;
}
