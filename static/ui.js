document.querySelectorAll('[data-open]').forEach(b=>b.onclick=()=>document.getElementById(b.dataset.open).showModal())
document.querySelectorAll('.close').forEach(b=>b.onclick=()=>b.closest('dialog').close())
