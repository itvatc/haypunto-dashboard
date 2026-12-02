import streamlit as st
import pandas as pd
import firebase_admin
from firebase_admin import credentials, firestore
from google.api_core.exceptions import ResourceExhausted
from datetime import datetime
import json
import os
import io

# ==============================================================================
# 1. CONFIGURACIÓN DE PÁGINA STREAMLIT
# ==============================================================================
st.set_page_config(
    page_title="HaypuntoLive - Centro de Control",
    page_icon="📡",
    layout="wide",
    initial_sidebar_state="collapsed"
)

# ==============================================================================
# 2. TABLA CORPORATIVA DE USUARIOS AUTORIZADOS
# ==============================================================================
USUARIOS_AUTORIZADOS = {
    "admin": "haypunto2026",
    "jtovar": "jtovar2026*",
    "cobranza": "cobranza2026",
    "coordinador": "pos2026"
}

# ==============================================================================
# 3. CONEXIÓN BLINDADA A FIREBASE FIRESTORE
# ==============================================================================
@st.cache_resource
def iniciar_firebase():
    if not firebase_admin._apps:
        cred_dict = None

        # Opción A: Secrets de Streamlit Cloud
        if "firebase" in st.secrets:
            raw_secret = st.secrets["firebase"]
            if isinstance(raw_secret, str):
                cred_dict = json.loads(raw_secret)
            else:
                cred_dict = dict(raw_secret)
        # Opción B: Raíz de Secrets
        elif "type" in st.secrets and st.secrets["type"] == "service_account":
            cred_dict = dict(st.secrets)
        # Opción C: Archivo local para pruebas en PC
        elif os.path.exists("firebase_key.json"):
            with open("firebase_key.json", "r", encoding="utf-8") as f:
                cred_dict = json.load(f)

        if not cred_dict:
            raise ValueError("No se encontraron credenciales válidas en st.secrets ni en firebase_key.json")

        # Limpieza obligatoria de saltos de línea en la llave privada
        if "private_key" in cred_dict and isinstance(cred_dict["private_key"], str):
            cred_dict["private_key"] = cred_dict["private_key"].replace("\\n", "\n")

        cred = credentials.Certificate(cred_dict)
        firebase_admin.initialize_app(cred)

    return firestore.client()

try:
    db = iniciar_firebase()
except Exception as e:
    st.error(f"Error conectando con Firebase: {e}")
    st.stop()

# ==============================================================================
# 4. FUNCIONES DE DATOS Y MANTENIMIENTO (CON AHORRO DE CUOTA)
# ==============================================================================
@st.cache_data(ttl=21600)
def cargar_datos_cartera():
    """Lee la cartera y la guarda en caché compartida por 6 horas (21600 seg)."""
    docs = db.collection("deudas").stream()
    registros = []
    for doc in docs:
        serial_id = doc.id.strip().upper()
        # Filtramos filas basura de sumatoria provenientes de Excel
        if serial_id in ["TOTAL", "TOTAL:", "SUBTOTAL"]:
            continue

        d = doc.to_dict()
        d["serial"] = doc.id
        d["monto"] = float(d.get("monto", 0.0) or 0.0)
        d["cliente"] = d.get("cliente", "Sin nombre")
        d["rif"] = d.get("rif", "---")
        d["cuotas"] = d.get("cuotas", 0)
        registros.append(d)
    return pd.DataFrame(registros)

@st.cache_data(ttl=1800)
def cargar_historial_notificaciones():
    """Lee solo los últimos 50 eventos y los guarda en caché por 30 minutos."""
    docs = db.collection("historial_notificaciones").limit(50).stream()
    historial = []
    for doc in docs:
        h = doc.to_dict()
        fecha = h.get("fecha_hora")
        fecha_str = fecha.strftime("%d/%m/%Y %H:%M:%S") if hasattr(fecha, "strftime") else "Reciente"
        historial.append({
            "Fecha y Hora": fecha_str,
            "Serial POS": h.get("serial", "---"),
            "RIF": h.get("rif", "---"),
            "Evento / Notificación": h.get("tipo_notificacion", "---")
        })
    return pd.DataFrame(historial)

def vaciar_coleccion_firestore(nombre_coleccion, limite_seguridad=19000):
    """
    Elimina los documentos de una colección en lotes seguros de 400 en 400.
    Tope de 19,000 para respetar los 20,000 borrados diarios gratuitos de Firebase.
    """
    coleccion_ref = db.collection(nombre_coleccion)
    total_borrados = 0

    while total_borrados < limite_seguridad:
        docs = list(coleccion_ref.limit(400).stream())
        if not docs:
            break  # Ya quedó 100% vacía

        batch = db.batch()
        for doc in docs:
            batch.delete(doc.reference)
            total_borrados += 1

        batch.commit()

    return total_borrados

# ==============================================================================
# 5. CONTROL DE SESIÓN Y LOGIN PRIVADO
# ==============================================================================
if "autenticado" not in st.session_state:
    st.session_state.autenticado = False
if "usuario_activo" not in st.session_state:
    st.session_state.usuario_activo = ""
if "analitica_cargada" not in st.session_state:
    st.session_state.analitica_cargada = False

def formulario_login():
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.markdown("<h2 style='text-align: center; color: #FFA500;'>🔒 Acceso Restringido - HaypuntoLive</h2>", unsafe_allow_html=True)
        st.markdown("<p style='text-align: center; color: #888;'>Ingrese con su usuario y contraseña autorizados.</p>", unsafe_allow_html=True)
        
        with st.form("form_login"):
            usuario_input = st.text_input("Usuario")
            clave_input = st.text_input("Contraseña", type="password")
            btn_entrar = st.form_submit_button("Iniciar Sesión", use_container_width=True)

            if btn_entrar:
                user_limpio = usuario_input.strip().lower()
                clave_limpia = clave_input.strip()

                if user_limpio in USUARIOS_AUTORIZADOS and USUARIOS_AUTORIZADOS[user_limpio] == clave_limpia:
                    st.session_state.autenticado = True
                    st.session_state.usuario_activo = user_limpio
                    st.rerun()
                else:
                    st.error("Credenciales incorrectas. Verifique su usuario o contraseña.")

if not st.session_state.autenticado:
    formulario_login()
    st.stop()

# ==============================================================================
# 6. ENCABEZADO Y NAVEGACIÓN PRINCIPAL
# ==============================================================================
col_header, col_logout = st.columns([8, 2])
with col_header:
    st.title("📡 HaypuntoLive - Panel Maestro")
    st.caption(f"Sesión activa: **{st.session_state.usuario_activo.upper()}** | Modo Ahorro Inteligente de Cuota Activo 🛡️")
with col_logout:
    if st.button("Cerrar Sesión", use_container_width=True):
        st.session_state.autenticado = False
        st.session_state.usuario_activo = ""
        st.rerun()

st.divider()

# Ordenadas de más ligera a más pesada para cuidar tus lecturas diarias
tab_campanas, tab_busqueda, tab_kpis = st.tabs([
    "📢 Campañas y Comunicados",
    "🔍 Consulta por Serial",
    "📊 Indicadores de Cartera"
])

# ------------------------------------------------------------------------------
# PESTAÑA 1: CENTRO DE CAMPAÑAS (GLOBAL, EXCEL ORDENADO E INDIVIDUAL)
# ------------------------------------------------------------------------------
with tab_campanas:
    st.subheader("📢 Centro de Comunicados y Campañas de Mercadeo")
    st.info("💡 **Filtro automático POS:** Si un equipo tiene deuda (`monto > 0`), ignorará la campaña y mostrará su cobro. Si está solvente, mostrará la campaña **una sola vez**.")

    subtab_global, subtab_excel, subtab_individual = st.tabs([
        "🎄 1. Masiva Global (Sin Archivo)",
        "📁 2. Lote por Excel / CSV (Varios Seriales)",
        "🎯 3. Un Solo Serial"
    ])

    # MODALIDAD 1: GLOBAL PARA TODA LA FLOTA
    with subtab_global:
        st.markdown("##### Enviar a TODOS los POS solventes del país")
        datos_global = {}
        cuota_agotada_global = False

        try:
            ref_global = db.collection("configuracion").document("anuncio_global")
            doc_global = ref_global.get()
            datos_global = doc_global.to_dict() if doc_global.exists else {}
        except ResourceExhausted:
            cuota_agotada_global = True
            st.warning("⚠️ Cuota diaria de lecturas gratuitas agotada por hoy. Se reinicia a las 4:00 AM (hora Venezuela).")
        except Exception as e:
            st.error(f"Aviso al leer configuración global: {e}")

        if not cuota_agotada_global:
            activo_actual = datos_global.get("activo", False)
            st.write(f"**Estatus actual del anuncio nacional:** {'🟢 ACTIVO EN CALLE' if activo_actual else '⚪ APAGADO'}")

        with st.form("form_global"):
            tit_g = st.text_input("Título de la Campaña", value=datos_global.get("titulo", "¡Feliz Navidad de parte de HayPunto! 🎄"))
            msg_g = st.text_area("Contenido del Mensaje", value=datos_global.get("mensaje", "Queremos desearle unas felices fiestas. Agradecemos su lealtad y compromiso. ¡Seguimos creciendo juntos!"))
            
            c1, c2 = st.columns(2)
            btn_act = c1.form_submit_button("🚀 Activar para Toda la Flota Solvente", use_container_width=True)
            btn_des = c2.form_submit_button("🛑 Apagar Anuncio Global", use_container_width=True)

        if btn_act:
            if tit_g and msg_g:
                try:
                    db.collection("configuracion").document("anuncio_global").set({
                        "activo": True,
                        "titulo": tit_g,
                        "mensaje": msg_g,
                        "tipo": "GLOBAL",
                        "fecha_actualizacion": datetime.now()
                    })
                    st.success("✅ ¡Campaña global encendida!")
                    st.rerun()
                except Exception as e:
                    st.error(f"No se pudo guardar en Firebase: {e}")
            else:
                st.error("Por favor completa el título y el mensaje.")

        if btn_des:
            try:
                db.collection("configuracion").document("anuncio_global").set({"activo": False}, merge=True)
                st.warning("⚠️ Campaña global apagada.")
                st.rerun()
            except Exception as e:
                st.error(f"No se pudo actualizar en Firebase: {e}")

    # MODALIDAD 2: LOTE ESPECÍFICO CON PLANTILLA EXCEL (.XLSX) POR COLUMNAS
    with subtab_excel:
        st.markdown("##### Enviar Bienvenidas o Promos a una lista específica de Seriales")
        st.write("Descarga la plantilla oficial en Excel, llena tus seriales ordenadamente por columnas y vuelve a subirla aquí:")

        df_plantilla = pd.DataFrame({
            "Serial": ["NDB300004370", "17326WL2689001"],
            "Titulo": ["¡Bienvenido a HayPunto! 🎉", "Aviso Especial ⭐"],
            "Mensaje": [
                "Estimado comercio, gracias por preferirnos. Revise su correo para ver su plan postventa.",
                "Queremos agradecerle por mantenerse al día con su servicio postventa."
            ]
        })

        buffer_excel = io.BytesIO()
        with pd.ExcelWriter(buffer_excel, engine="openpyxl") as writer:
            df_plantilla.to_excel(writer, index=False, sheet_name="Campanas")

        st.download_button(
            label="📥 Descargar Plantilla Ordenada en Excel (.xlsx)",
            data=buffer_excel.getvalue(),
            file_name="Plantilla_Campana_Seriales.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )

        archivo_lote = st.file_uploader("Arrastra aquí tu archivo Excel (.xlsx) con los seriales", type=["xlsx", "xls", "csv"])

        if archivo_lote is not None:
            try:
                if archivo_lote.name.endswith(".csv"):
                    df_lote = pd.read_csv(archivo_lote, sep=None, engine="python", encoding="utf-8-sig")
                else:
                    df_lote = pd.read_excel(archivo_lote)

                df_lote.columns = [c.strip().capitalize().replace("í", "i").replace("Í", "I") for c in df_lote.columns]
                st.write(f"✅ Vista previa ordenada ({len(df_lote)} equipos detectados):")
                st.dataframe(df_lote.head(5), use_container_width=True, hide_index=True)

                if st.button("📤 Programar Campaña para estos Seriales", use_container_width=True):
                    if "Serial" not in df_lote.columns or "Mensaje" not in df_lote.columns:
                        st.error("❌ El archivo debe contener las columnas 'Serial' y 'Mensaje'.")
                    else:
                        batch = db.batch()
                        cont_lote = 0
                        enviados = 0

                        with st.spinner("Sincronizando mensajes con Firebase..."):
                            for _, fila in df_lote.iterrows():
                                ser = str(fila.get("Serial", "")).strip().upper()
                                tit = str(fila.get("Titulo", "Comunicado HayPunto 🎉")).strip()
                                msg = str(fila.get("Mensaje", "")).strip()

                                if ser and ser != "NAN" and msg and msg != "NAN":
                                    ref_doc = db.collection("deudas").document(ser)
                                    # merge=True preserva el monto de deuda si el comercio debe dinero
                                    batch.set(ref_doc, {
                                        "campana_activa": True,
                                        "campana_titulo": tit,
                                        "campana_mensaje": msg,
                                        "fecha_campana": datetime.now()
                                    }, merge=True)
                                    cont_lote += 1
                                    enviados += 1

                                    if cont_lote == 400:
                                        batch.commit()
                                        batch = db.batch()
                                        cont_lote = 0

                            if cont_lote > 0:
                                batch.commit()

                        st.success(f"🎉 ¡Listo! Se programó la campaña para **{enviados} terminales**.")
            except Exception as e:
                st.error(f"Error procesando el archivo o guardando en Firebase: {e}")

    # MODALIDAD 3: UN SOLO SERIAL RÁPIDO
    with subtab_individual:
        st.markdown("##### Enviar Mensaje Directo a 1 Solo Terminal")
        with st.form("form_individual"):
            serial_ind = st.text_input("Serial del POS (ej: NDB300004370)").strip().upper()
            tit_ind = st.text_input("Título", value="¡Bienvenido a HayPunto! 🎉")
            msg_ind = st.text_area("Mensaje Personalizado", value="Estimado comercio, bienvenido a nuestro servicio. Revise su correo registrado para conocer el detalle de su plan postventa.")
            btn_enviar_ind = st.form_submit_button("📲 Enviar Notificación al POS", use_container_width=True)

        if btn_enviar_ind:
            if serial_ind and msg_ind:
                try:
                    db.collection("deudas").document(serial_ind).set({
                        "campana_activa": True,
                        "campana_titulo": tit_ind,
                        "campana_mensaje": msg_ind,
                        "campana_tipo": "INDIVIDUAL",
                        "fecha_campana": datetime.now()
                    }, merge=True)
                    st.success(f"✅ Campaña programada exitosamente para el serial **{serial_ind}**.")
                except Exception as e:
                    st.error(f"Error al enviar a Firebase: {e}")
            else:
                st.error("Debes completar el serial y el mensaje.")

# ------------------------------------------------------------------------------
# PESTAÑA 2: CONSULTA POR SERIAL (CONSUME SOLO 1 LECTURA)
# ------------------------------------------------------------------------------
with tab_busqueda:
    st.subheader("Verificar Estatus de un Terminal Específico")
    serial_buscado = st.text_input("Ingrese el Serial del Hardware (ej: NDB300004370):").strip().upper()

    if st.button("Buscar en Firebase", use_container_width=True):
        if not serial_buscado:
            st.warning("Por favor ingrese un número de serial válido.")
        else:
            try:
                doc_ref = db.collection("deudas").document(serial_buscado).get()
                if doc_ref.exists:
                    datos = doc_ref.to_dict()
                    monto = float(datos.get("monto", 0.0) or 0.0)
                    rif = datos.get("rif", "---")
                    cliente = datos.get("cliente", "---")
                    campana_act = datos.get("campana_activa", False)

                    st.success(f"Registro Encontrado: {serial_buscado}")
                    col_d1, col_d2, col_d3 = st.columns(3)
                    col_d1.write(f"**Cliente:** {cliente}")
                    col_d2.write(f"**RIF:** {rif}")
                    col_d3.write(f"**Monto Pendiente:** USD {monto:.2f}")

                    if monto <= 0.0:
                        st.info("🟢 Estatus: SOLVENTE (Habilitado para campañas)")
                        if campana_act:
                            st.caption(f"📢 Campaña asignada: **{datos.get('campana_titulo', '')}** — {datos.get('campana_mensaje', '')}")
                    elif monto <= 120.0:
                        st.warning("⚠️ Estatus: CUOTA PENDIENTE (Campañas bloqueadas por deuda)")
                    else:
                        st.error("🚨 Estatus: ATENCIÓN REQUERIDA (Campañas bloqueadas por mora grave)")
                else:
                    st.info(f"🟢 El serial **{serial_buscado}** NO aparece en el reporte de deudas. Operará como **SOLVENTE**.")
            except ResourceExhausted:
                st.error("🛑 Se alcanzó el límite diario gratuito de lecturas en Firebase (50,000 lecturas/día). Se reinicia a las 4:00 AM (hora de Venezuela).")
            except Exception as e:
                st.error(f"Error consultando el serial: {e}")

# ------------------------------------------------------------------------------
# PESTAÑA 3: INDICADORES DE CARTERA (BAJO DEMANDA + CACHÉ COMPARTIDO 6 HORAS)
# ------------------------------------------------------------------------------
with tab_kpis:
    st.subheader("Estado General de la Cartera con Deuda")
    st.caption("🛡️ **Modo Ahorro Activo:** Los indicadores leen la cartera solo bajo petición y se guardan en memoria compartida por 6 horas para todos los usuarios.")

    col_btn1, col_btn2 = st.columns(2)
    if col_btn1.button("📊 Cargar / Mostrar Analítica de Cartera", use_container_width=True):
        st.session_state.analitica_cargada = True
    if col_btn2.button("🔄 Forzar Refresco desde Firebase", use_container_width=True):
        st.cache_data.clear()
        st.session_state.analitica_cargada = True

    if st.session_state.analitica_cargada:
        try:
            with st.spinner("Consultando registros de cartera..."):
                df_cartera = cargar_datos_cartera()
                df_historial = cargar_historial_notificaciones()

            if not df_cartera.empty:
                df_morosos = df_cartera[df_cartera["monto"] > 0]
                total_morosos = len(df_morosos)
                deuda_leve = len(df_morosos[df_morosos["monto"] <= 120])
                deuda_grave = len(df_morosos[df_morosos["monto"] > 120])
                monto_total_usd = df_morosos["monto"].sum()

                c1, c2, c3, c4 = st.columns(4)
                c1.metric("Deuda Total por Cobrar", f"USD ${monto_total_usd:,.2f}")
                c2.metric("Total POS con Deuda", f"{total_morosos:,} POS")
                c3.metric("Deuda Preventiva (≤ $120)", f"{deuda_leve:,} POS", delta="1 a 3 cuotas", delta_color="off")
                c4.metric("Mora Grave (> $120)", f"{deuda_grave:,} POS", delta="Riesgo suspensión", delta_color="inverse")

                st.divider()

                col_graf, col_top = st.columns([1, 1])
                with col_graf:
                    st.markdown("#### Distribución de Cartera Morosa")
                    df_chart = pd.DataFrame({
                        "Tramo de Deuda": ["Cuota Pendiente (≤ $120)", "Mora Grave (> $120)"],
                        "Cantidad de POS": [deuda_leve, deuda_grave]
                    }).set_index("Tramo de Deuda")
                    st.bar_chart(df_chart, color="#FFA500")

                with col_top:
                    st.markdown("#### Top 10 Comercios con Mayor Saldo Pendiente")
                    df_top10 = df_morosos.sort_values(by="monto", ascending=False).head(10)
                    if not df_top10.empty:
                        st.dataframe(
                            df_top10[["serial", "cliente", "rif", "cuotas", "monto"]].rename(
                                columns={"serial": "Serial", "cliente": "Comercio", "rif": "RIF", "cuotas": "Cuotas", "monto": "Deuda (USD)"}
                            ),
                            use_container_width=True,
                            hide_index=True
                        )

                csv_cartera = df_morosos.to_csv(index=False).encode("utf-8")
                st.download_button(
                    label="📥 Descargar Reporte de Deudores (CSV)",
                    data=csv_cartera,
                    file_name=f"deudores_haypunto_{datetime.now().strftime('%Y%m%d')}.csv",
                    mime="text/csv"
                )
            else:
                st.info("Actualmente la colección 'deudas' está vacía o no registra comercios con mora.")

            st.divider()
            st.markdown("#### 📡 Últimas 50 Confirmaciones desde los POS")
            if not df_historial.empty:
                st.dataframe(df_historial, use_container_width=True, hide_index=True)
            else:
                st.caption("No hay eventos registrados en el historial.")

        except ResourceExhausted:
            st.error("🛑 **Cuota diaria gratuita alcanzada en Firebase:** El contador de Google se reinicia a las **4:00 AM (hora de Venezuela)**.")
        except Exception as e:
            st.error(f"Error cargando indicadores: {e}")

# ==============================================================================
# 7. ZONA EXCLUSIVA DE MANTENIMIENTO Y PILOTO (SOLO VISIBLE PARA 'ADMIN')
# ==============================================================================
if st.session_state.usuario_activo == "admin":
    st.divider()
    with st.expander("🛠️ Zona de Mantenimiento y Reseteo para Piloto / Lanzamiento (Solo Admin)"):
        st.warning(
            "⚠️ **Atención:** Estas acciones borran documentos directamente en Firebase Firestore. "
            "El plan gratuito permite eliminar hasta **20,000 documentos por día**."
        )

        col_del1, col_del2 = st.columns(2)

        # Botón 1: Limpiar colección 'deudas'
        with col_del1:
            st.markdown("##### 1. Limpiar Cartera (`deudas`)")
            confirmar_deudas = st.checkbox("Confirmo vaciar toda la colección 'deudas'")
            if st.button("🗑️ Vaciar Colección Deudas", disabled=not confirmar_deudas, use_container_width=True):
                try:
                    with st.spinner("Eliminando registros antiguos por lotes..."):
                        borrados = vaciar_coleccion_firestore("deudas")
                        st.cache_data.clear()
                    st.success(f"✅ ¡Limpieza completada! Se eliminaron **{borrados:,}** documentos de 'deudas'.")
                except Exception as e:
                    st.error(f"Proceso detenido (verifica cuota disponible): {e}")

        # Botón 2: Limpiar colección 'historial_notificaciones'
        with col_del2:
            st.markdown("##### 2. Limpiar Historial de Pruebas")
            confirmar_hist = st.checkbox("Confirmo borrar el 'historial_notificaciones'")
            if st.button("🧹 Vaciar Historial POS", disabled=not confirmar_hist, use_container_width=True):
                try:
                    with st.spinner("Limpiando historial de pruebas..."):
                        borrados_h = vaciar_coleccion_firestore("historial_notificaciones")
                        st.cache_data.clear()
                    st.success(f"✅ ¡Historial como nuevo! Se borraron **{borrados_h:,}** registros.")
                except Exception as e:
                    st.error(f"Error limpiando historial: {e}")

        st.divider()

        # Cargador rápido de Cartera de Deudas para el Piloto
        st.markdown("##### 📥 3. Subir Nueva Cartera Limpia de Deudas (Piloto / Producción)")
        st.caption("Descarga la plantilla o sube un Excel (`.xlsx`) con las columnas: **`Serial`**, **`Cliente`**, **`Rif`**, **`Cuotas`**, **`Monto`**.")

        # Plantilla descargable para cargar cartera de deudas
        df_plantilla_deuda = pd.DataFrame({
            "Serial": ["17286WL26748262", "NDB300004370"],
            "Cliente": ["COMERCIALIZADORA DE TODO Y +, C.A.", "PANADERIA EL SOL, C.A."],
            "Rif": ["J412152386", "J300123456"],
            "Cuotas": [3, 0],
            "Monto": [90.0, 0.0]
        })
        buf_deuda = io.BytesIO()
        with pd.ExcelWriter(buf_deuda, engine="openpyxl") as writer:
            df_plantilla_deuda.to_excel(writer, index=False, sheet_name="Deudas_Piloto")

        st.download_button(
            label="📥 Descargar Plantilla para Cartera de Deudas (.xlsx)",
            data=buf_deuda.getvalue(),
            file_name="Plantilla_Cartera_Piloto.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )

        archivo_piloto = st.file_uploader("Selecciona el Excel con los clientes de la prueba piloto", type=["xlsx", "xls", "csv"], key="up_piloto")
        if archivo_piloto is not None:
            try:
                df_p = pd.read_csv(archivo_piloto, sep=None, engine="python", encoding="utf-8-sig") if archivo_piloto.name.endswith(".csv") else pd.read_excel(archivo_piloto)
                df_p.columns = [c.strip().capitalize() for c in df_p.columns]
                st.dataframe(df_p.head(10), use_container_width=True, hide_index=True)

                if st.button("🚀 Cargar estos Clientes a 'deudas'", use_container_width=True):
                    if "Serial" not in df_p.columns or "Monto" not in df_p.columns:
                        st.error("❌ El Excel debe incluir al menos las columnas 'Serial' y 'Monto'.")
                    else:
                        batch_p = db.batch()
                        cargados = 0
                        with st.spinner("Subiendo cartera del piloto a Firebase..."):
                            for _, f in df_p.iterrows():
                                ser_p = str(f.get("Serial", "")).strip().upper()
                                if ser_p and ser_p not in ["NAN", "TOTAL", "TOTAL:", "SUBTOTAL"]:
                                    ref_p = db.collection("deudas").document(ser_p)
                                    batch_p.set(ref_p, {
                                        "cliente": str(f.get("Cliente", "Comercio")).strip(),
                                        "rif": str(f.get("Rif", "---")).strip().upper(),
                                        "cuotas": int(float(f.get("Cuotas", 0) or 0)),
                                        "monto": float(f.get("Monto", 0.0) or 0)
                                    })
                                    cargados += 1
                                    if cargados % 400 == 0:
                                        batch_p.commit()
                                        batch_p = db.batch()
                            if cargados % 400 != 0:
                                batch_p.commit()
                            st.cache_data.clear()
                        st.success(f"🎉 ¡Base de datos lista! Se cargaron **{cargados}** comercios para tu piloto.")
            except Exception as e:
                st.error(f"Error procesando el archivo de cartera: {e}")
