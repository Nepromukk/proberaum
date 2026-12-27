//! Bilder per DDP (UDP) an die WLED-Geräte schicken. Aufbau der Pakete wie in ddp.py.

use crate::party::Party;
use socket2::{Domain, Protocol, SockAddr, Socket, Type};
use std::net::{Ipv4Addr, SocketAddr, ToSocketAddrs};
use std::sync::mpsc::{channel, Receiver};
use std::time::Duration;

const MAX_PAYLOAD: usize = 1440; // 480 Pixel, passt sicher in ein WLAN-Paket
const PRIORITY: u32 = 48 << 2; // Vorrang im WLAN (DSCP CS6). Windows ignoriert das ohne QoS-Richtlinie

/// Pakete für ein Bild. Nur das letzte trägt das Zeichen „jetzt anzeigen“.
pub fn packets(rgb: &[u8], seq: u8, mut each: impl FnMut(&[u8])) {
    let mut buf = Vec::with_capacity(10 + MAX_PAYLOAD);
    let count = rgb.len().div_ceil(MAX_PAYLOAD).max(1);
    for k in 0..count {
        let at = k * MAX_PAYLOAD;
        let part = &rgb[at..rgb.len().min(at + MAX_PAYLOAD)];
        buf.clear();
        buf.extend([0x40 | (k + 1 == count) as u8, seq & 0x0f, 0x0b, 1]);
        buf.extend((at as u32).to_be_bytes());
        buf.extend((part.len() as u16).to_be_bytes());
        buf.extend(part);
        each(&buf);
    }
}

pub struct Sender {
    socket: Socket,
    /// Adresse je Gerät. Leer, solange der Name nicht gefunden wurde oder das Gerät aus ist.
    addrs: Vec<Option<SockAddr>>,
    found: Receiver<(usize, SocketAddr)>,
    seq: u8,
    pub errors: u64,
}

impl Sender {
    pub fn new(party: &Party) -> Result<Sender, String> {
        let socket = Socket::new(Domain::IPV4, Type::DGRAM, Some(Protocol::UDP))
            .and_then(|s| s.set_nonblocking(true).map(|()| s))
            .and_then(|s| s.bind(&SocketAddr::from((Ipv4Addr::UNSPECIFIED, 0)).into()).map(|()| s))
            .map_err(|e| format!("Netzwerk lässt sich nicht öffnen: {e}"))?;
        let _ = socket.set_tos_v4(PRIORITY); // ohne Vorrang geht es auch
        let (tell, found) = channel();
        let mut names = Vec::new();
        let mut addrs = Vec::new();
        for (i, c) in party.controllers.iter().enumerate() {
            let ip = c.host.parse::<Ipv4Addr>().ok().filter(|_| c.enabled);
            addrs.push(ip.map(|ip| SocketAddr::from((ip, c.port)).into()));
            if c.enabled && ip.is_none() {
                names.push((i, c.host.clone(), c.port));
            }
        }
        if !names.is_empty() {
            // Gerätenamen im Hintergrund suchen, das Licht der anderen läuft schon
            std::thread::spawn(move || loop {
                for (i, host, port) in &names {
                    let hit = (host.as_str(), *port).to_socket_addrs().ok().and_then(|mut a| a.find(SocketAddr::is_ipv4));
                    if hit.is_some_and(|a| tell.send((*i, a)).is_err()) {
                        return;
                    }
                }
                std::thread::sleep(Duration::from_secs(10));
            });
        }
        Ok(Sender { socket, addrs, found, seq: 0, errors: 0 })
    }

    pub fn send(&mut self, images: &[Vec<u8>]) {
        while let Ok((i, addr)) = self.found.try_recv() {
            self.addrs[i] = Some(addr.into());
        }
        self.seq = self.seq % 15 + 1;
        for (image, addr) in images.iter().zip(&self.addrs) {
            let Some(addr) = addr else { continue };
            packets(image, self.seq, |p| {
                // Netz weg oder Puffer voll: Bild verwerfen, das nächste kommt gleich
                if self.socket.send_to(p, addr).is_err() {
                    self.errors += 1;
                }
            });
        }
    }
}

#[cfg(test)]
mod tests {
    use super::packets;

    #[test]
    fn long_image_is_split() {
        let rgb: Vec<u8> = (0..1500).map(|i| i as u8).collect();
        let mut got = Vec::new();
        packets(&rgb, 7, |p| got.push(p.to_vec()));
        assert_eq!(got.len(), 2);
        assert_eq!(got[0][..10], [0x40, 7, 0x0b, 1, 0, 0, 0, 0, 5, 160]);
        assert_eq!(got[1][..10], [0x41, 7, 0x0b, 1, 0, 0, 5, 160, 0, 60]);
        assert_eq!([&got[0][10..], &got[1][10..]].concat(), rgb);
    }
}
