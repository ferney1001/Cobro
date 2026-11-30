from datetime import datetime, timedelta

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q, Sum
from django.http import JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.utils import timezone

from clientes.models import Cliente

from .forms import (
    PrestamoForm,
    PrestamoEditarForm,
    CuotaExtraordinariaForm,
    PagoForm
)

from .models import (
    Prestamo,
    Cuota,
    Pago,
    sumar_meses
)
from django.contrib import messages
from decimal import Decimal


@login_required
def crear_prestamo(request):

    if request.method == 'POST':

        formulario = PrestamoForm(request.POST)

        if formulario.is_valid():

            try:
                with transaction.atomic():

                    # Guardar el préstamo.
                    prestamo = formulario.save()

                    # Generar todas sus cuotas.
                    prestamo.crear_cuotas()

                messages.success(
                    request,
                    f'¡Préstamo #{prestamo.numero_prestamo} creado correctamente!'
                )

                return redirect('crear_prestamo')

            except Exception as error:
                messages.error(
                    request,
                    f'No se pudo crear el préstamo: {error}'
                )

    else:
        formulario = PrestamoForm()

    return render(
        request,
        'prestamos/crear_prestamo.html',
        {
            'formulario': formulario
        }
    )

@login_required
def lista_prestamos(request):

    texto = request.GET.get(
        'q',
        ''
    ).strip()

    estado = request.GET.get(
        'estado',
        'por_pagar'
    )

    if estado not in ['por_pagar', 'pagados']:
        estado = 'por_pagar'

    prestamos = (
        Prestamo.objects
        .select_related('cliente')
        .prefetch_related('cuotas__pagos')
    )

    # Buscar cliente dentro de la sección seleccionada
    if texto:
        palabras = texto.split()
        consulta = Q()

        for palabra in palabras:
            consulta &= (
                Q(cliente__nombre__icontains=palabra)
                |
                Q(cliente__apellido__icontains=palabra)
            )

        prestamos = prestamos.filter(consulta)

    prestamos_resultado = []

    for prestamo in prestamos:

        total_prestamo = 0
        total_pagado = 0

        for cuota in prestamo.cuotas.all():

            total_prestamo += cuota.valor

            for pago in cuota.pagos.all():
                total_pagado += pago.monto

        pendiente = total_prestamo - total_pagado

        if pendiente <= 0:
            estado_calculado = 'pagado'

        elif total_pagado > 0:
            estado_calculado = 'abono'

        else:
            estado_calculado = 'pendiente'

        # PRÉSTAMOS PAGADOS
        if estado == 'pagados':

            if estado_calculado != 'pagado':
                continue

        # PRÉSTAMOS POR PAGAR
        else:

            if estado_calculado == 'pagado':
                continue

        prestamo.total_prestamo = total_prestamo
        prestamo.total_pagado = total_pagado
        prestamo.pendiente = max(
            pendiente,
            0
        )
        prestamo.estado_calculado = estado_calculado

        # Indicar si el préstamo tiene pagos registrados.
        prestamo.tiene_pagos = total_pagado > 0
        prestamos_resultado.append(
            prestamo
        )

    # Sin búsqueda: máximo 10
    if not texto:
        prestamos_resultado = prestamos_resultado[:10]

    return render(
        request,
        'prestamos/lista_prestamos.html',
        {
            'prestamos': prestamos_resultado,
            'busqueda': texto,
            'estado': estado,
        }
    )


@login_required
def eliminar_prestamo(request, prestamo_id):

    prestamo = get_object_or_404(
        Prestamo.objects.select_related('cliente'),
        id=prestamo_id
    )

    # Recordar desde dónde se inició la eliminación.
    origen = request.GET.get(
        'origen',
        request.POST.get('origen', '')
    )

    estado = request.GET.get(
        'estado',
        request.POST.get('estado', 'por_pagar')
    )

    cliente_id = prestamo.cliente_id

    # Obtener las cuotas del préstamo y sus pagos.
    cuotas = (
        Cuota.objects
        .filter(prestamo=prestamo)
        .prefetch_related('pagos')
    )

    total_cuotas = 0
    total_pagado = 0

    for cuota in cuotas:

        total_cuotas += cuota.valor

        for pago in cuota.pagos.all():
            total_pagado += pago.monto

    # Comprobar si existe algún registro de pago.
    tiene_pagos = Pago.objects.filter(
        cuota__prestamo=prestamo
    ).exists()

    # Hay pagos, pero todavía existe saldo pendiente.
    tiene_abonos_pendientes = (
        tiene_pagos and total_pagado < total_cuotas
    )

    # Bloquear préstamos con abonos o cuotas pendientes.
    if tiene_abonos_pendientes:

        messages.error(
            request,
            'No se puede eliminar este préstamo porque tiene pagos o abonos pendientes.'
        )

        if origen == 'contabilidad_cliente':

            return redirect(
                f"{reverse('contabilidad_cliente')}?cliente={cliente_id}"
            )

        return redirect(
            f"{reverse('lista_prestamos')}?estado={estado}"
        )

    # Mostrar la confirmación antes de eliminar.
    if request.method == 'GET':

        return render(
            request,
            'prestamos/eliminar_prestamo.html',
            {
                'prestamo': prestamo,
                'origen': origen,
                'estado': estado,
            }
        )

    # Volver a comprobar antes de eliminar mediante POST.
    if request.method == 'POST':

        # Revalidar los pagos para proteger la eliminación.
        pagos_actuales = Pago.objects.filter(
            cuota__prestamo=prestamo
        ).exists()

        total_pagado_actual = Pago.objects.filter(
            cuota__prestamo=prestamo
        ).aggregate(
            total=Sum('monto')
        )['total'] or 0

        total_cuotas_actual = Cuota.objects.filter(
            prestamo=prestamo
        ).aggregate(
            total=Sum('valor')
        )['total'] or 0

        if (
            pagos_actuales
            and total_pagado_actual < total_cuotas_actual
        ):

            messages.error(
                request,
                'No se puede eliminar este préstamo porque tiene pagos o abonos pendientes.'
            )

            if origen == 'contabilidad_cliente':

                return redirect(
                    f"{reverse('contabilidad_cliente')}?cliente={cliente_id}"
                )

            return redirect(
                f"{reverse('lista_prestamos')}?estado={estado}"
            )

        numero_prestamo = prestamo.numero_prestamo

        prestamo.delete()

        messages.success(
            request,
            f'El préstamo #{numero_prestamo} fue eliminado correctamente.'
        )

        if origen == 'contabilidad_cliente':

            return redirect(
                f"{reverse('contabilidad_cliente')}?cliente={cliente_id}"
            )

        return redirect(
            f"{reverse('lista_prestamos')}?estado={estado}"
        )

    return redirect('lista_prestamos')

@login_required
def detalle_prestamo(request, prestamo_id):

    prestamo = get_object_or_404(
        Prestamo.objects.select_related('cliente'),
        id=prestamo_id
    )

    cuotas = (
        Cuota.objects
        .filter(prestamo=prestamo)
        .prefetch_related('pagos')
        .order_by('numero')
    )

    tiene_pagos = False

    total_cuotas = 0
    total_pagado = 0

    for cuota in cuotas:

        abonado = sum(
            pago.monto
            for pago in cuota.pagos.all()
        )

        if abonado > 0:
            tiene_pagos = True

        pendiente = cuota.valor - abonado

        if abonado <= 0:

            estado = 'pendiente'

        elif pendiente > 0:

            estado = 'abono'

        else:

            estado = 'pagada'

        cuota.abonado = abonado

        cuota.pendiente = max(
            pendiente,
            0
        )

        cuota.estado_calculado = estado

        total_cuotas += cuota.valor

        total_pagado += abonado

    # =========================================
    # RESUMEN DEL PRÉSTAMO
    # =========================================

    if prestamo.tipo_prestamo == 'solo_intereses':

        interes = total_cuotas

        total = total_cuotas

    else:

        total = total_cuotas

        interes = (
            total_cuotas -
            prestamo.monto
        )

    pendiente_total = (
        total -
        total_pagado
    )

    return render(
        request,
        'prestamos/detalle_prestamo.html',
        {
            'prestamo': prestamo,
            'cuotas': cuotas,
            'interes': interes,
            'total': total,
            'total_pagado': total_pagado,
            'pendiente_total': max(
                pendiente_total,
                0
            ),
            'tiene_pagos': tiene_pagos,
        }
    )

@login_required
def editar_prestamo(request, prestamo_id):
    prestamo = get_object_or_404(
        Prestamo.objects.select_related('cliente'),
        id=prestamo_id
    )

    tiene_pagos = Pago.objects.filter(
        cuota__prestamo=prestamo
    ).exists()

    # Los préstamos inactivos siguen bloqueados.
    if not prestamo.activo:
        return render(
            request,
            'prestamos/editar_prestamo_bloqueado.html',
            {
                'prestamo': prestamo,
                'tiene_pagos': tiene_pagos
            }
        )

    # Si ya tiene pagos, solo permitimos agregar cuotas extraordinarias.
    if tiene_pagos:
        cuotas = list(
            Cuota.objects.filter(
                prestamo=prestamo
            ).prefetch_related('pagos').order_by('numero')
        )

        for cuota in cuotas:
            cuota.abonado = sum(
                (pago.monto for pago in cuota.pagos.all()),
                Decimal('0')
            )

            cuota.pendiente = max(
                cuota.valor - cuota.abonado,
                Decimal('0')
            )

        if request.method == 'POST':
            formulario_extra = CuotaExtraordinariaForm(request.POST)

            if formulario_extra.is_valid():
                with transaction.atomic():
                    prestamo_bloqueado = Prestamo.objects.select_for_update().get(
                        pk=prestamo.pk
                    )

                    ultima_cuota = Cuota.objects.filter(
                        prestamo=prestamo_bloqueado
                    ).order_by('-numero').first()

                    numero_nuevo = (
                        ultima_cuota.numero + 1
                        if ultima_cuota
                        else 1
                    )

                    fecha_base = (
                        ultima_cuota.fecha_cobro
                        if ultima_cuota
                        else prestamo_bloqueado.fecha_primer_cobro
                    )

                    if prestamo_bloqueado.frecuencia == 'diaria':
                        fecha_nueva = fecha_base + timedelta(days=1)

                    elif prestamo_bloqueado.frecuencia == 'semanal':
                        fecha_nueva = fecha_base + timedelta(days=7)

                    elif prestamo_bloqueado.frecuencia == 'quincenal':
                        fecha_nueva = fecha_base + timedelta(days=15)

                    elif prestamo_bloqueado.frecuencia == 'mensual':
                        fecha_nueva = sumar_meses(fecha_base, 1)

                    else:
                        formulario_extra.add_error(
                            None,
                            'La frecuencia del préstamo no es válida.'
                        )
                        fecha_nueva = None

                    if fecha_nueva:
                        Cuota.objects.create(
                            prestamo=prestamo_bloqueado,
                            numero=numero_nuevo,
                            fecha_cobro=fecha_nueva,
                            valor=formulario_extra.cleaned_data['valor'],
                            es_extraordinaria=True
                        )

                if fecha_nueva:
                    messages.success(
                        request,
                        'La cuota extraordinaria se agregó correctamente.'
                    )
                    return redirect(
                        'editar_prestamo',
                        prestamo_id=prestamo.id
                    )

        else:
            formulario_extra = CuotaExtraordinariaForm()

        return render(
            request,
            'prestamos/editar_prestamo_con_pagos.html',
            {
                'prestamo': prestamo,
                'cuotas': cuotas,
                'formulario_extra': formulario_extra
            }
        )

    # Si todavía no tiene pagos, conserva la edición normal.
    if request.method == 'POST':
        formulario = PrestamoEditarForm(
            request.POST,
            instance=prestamo
        )

        if formulario.is_valid():
            with transaction.atomic():
                prestamo_editado = formulario.save(commit=False)
                prestamo_editado.save()

                prestamo_editado.cuotas.all().delete()
                prestamo_editado.crear_cuotas()

            return redirect(
                'detalle_prestamo',
                prestamo_id=prestamo_editado.id
            )

    else:
        formulario = PrestamoEditarForm(instance=prestamo)

    return render(
        request,
        'prestamos/editar_prestamo.html',
        {
            'formulario': formulario,
            'prestamo': prestamo
        }
    )

@login_required
def buscar_clientes(request):

    texto = request.GET.get(
        'q',
        ''
    ).strip()

    if not texto:

        return JsonResponse(
            [],
            safe=False
        )

    palabras = texto.split()

    consulta = Q()

    for palabra in palabras:

        consulta &= (
            Q(
                nombre__icontains=palabra
            )
            |
            Q(
                apellido__icontains=palabra
            )
        )

    clientes = Cliente.objects.filter(
        consulta,
        activo=True
    ).order_by(
        'nombre',
        'apellido'
    )[:10]

    resultados = [
        {
            'id': cliente.id,
            'nombre': (
                f'{cliente.nombre} '
                f'{cliente.apellido}'
            )
        }

        for cliente in clientes
    ]

    return JsonResponse(
        resultados,
        safe=False
    )

@login_required
def buscar_prestamos_cliente(request):

    cliente_id = request.GET.get('cliente_id')

    if not cliente_id:
        return JsonResponse([], safe=False)

    prestamos = Prestamo.objects.filter(
        cliente_id=cliente_id
    ).prefetch_related(
        'cuotas__pagos'
    ).order_by(
        'numero_prestamo'
    )

    resultados = []

    for prestamo in prestamos:

        saldo_pendiente = Decimal('0.00')

        for cuota in prestamo.cuotas.all():

            abonado = sum(
                (pago.monto for pago in cuota.pagos.all()),
                Decimal('0.00')
            )

            pendiente = cuota.valor - abonado

            if pendiente > Decimal('0.00'):
                saldo_pendiente += pendiente

        if saldo_pendiente > Decimal('0.00'):

            resultados.append({
                'id': prestamo.id,
                'numero': prestamo.numero_prestamo,
                'monto': str(prestamo.monto),
                'saldo_pendiente': str(saldo_pendiente)
            })

    return JsonResponse(
        resultados,
        safe=False
    )

@login_required
def registrar_pago(request, cuota_id):

    cuota = get_object_or_404(
        Cuota.objects.select_related(
            'prestamo',
            'prestamo__cliente'
        ),
        id=cuota_id
    )

    # Calcular el pendiente de la cuota actual.
    abonado = cuota.pagos.aggregate(
        total=Sum('monto')
    )['total'] or 0

    pendiente = cuota.valor - abonado

    if pendiente <= 0:

        if cuota.estado != 'pagada':
            cuota.estado = 'pagada'
            cuota.save(update_fields=['estado'])

        return render(
            request,
            'prestamos/pago_bloqueado.html',
            {'cuota': cuota}
        )

    # Obtener las cuotas futuras pendientes.
    cuotas_siguientes = (
        Cuota.objects
        .filter(
            prestamo=cuota.prestamo,
            numero__gt=cuota.numero
        )
        .prefetch_related('pagos')
        .order_by('numero')
    )

    cuotas_disponibles = []

    for cuota_futura in cuotas_siguientes:

        abonado_futuro = sum(
            pago.monto
            for pago in cuota_futura.pagos.all()
        )

        pendiente_futuro = (
            cuota_futura.valor - abonado_futuro
        )

        if pendiente_futuro > 0:
            cuota_futura.abonado_calculado = abonado_futuro
            cuota_futura.pendiente_calculado = pendiente_futuro
            cuotas_disponibles.append(cuota_futura)

    # Procesar el formulario.
    if request.method == 'POST':

        formulario = PagoForm(request.POST)

        if formulario.is_valid():

            monto_recibido = formulario.cleaned_data['monto']

            incluir_siguientes = (
                request.POST.get('incluir_siguientes') == '1'
            )

            ids_seleccionados = request.POST.getlist(
                'cuotas_siguientes'
            )

            # Evitar cuotas duplicadas en la selección.
            if len(ids_seleccionados) != len(set(ids_seleccionados)):

                formulario.add_error(
                    None,
                    'Hay cuotas seleccionadas más de una vez.'
                )
                
            # Preparar las cuotas donde se aplicará el dinero.
            if not formulario.errors:

                cuotas_destino = [cuota]

                if incluir_siguientes and ids_seleccionados:

                    cuotas_seleccionadas = list(
                        Cuota.objects
                        .filter(
                            prestamo=cuota.prestamo,
                            numero__gt=cuota.numero,
                            id__in=ids_seleccionados
                        )
                        .prefetch_related('pagos')
                        .order_by('numero')
                    )

                    ids_validos = {
                        str(c.id)
                        for c in cuotas_seleccionadas
                    }

                    ids_disponibles = {
                        str(c.id)
                        for c in cuotas_disponibles
                    }

                    # Validar que sean cuotas futuras pendientes
                    # del mismo préstamo.
                    if (
                        len(cuotas_seleccionadas) != len(ids_seleccionados)
                        or not set(ids_seleccionados).issubset(ids_validos)
                        or not set(ids_seleccionados).issubset(ids_disponibles)
                    ):

                        formulario.add_error(
                            None,
                            (
                                'Una o más cuotas seleccionadas '
                                'ya no están disponibles. Recarga la página.'
                            )
                        )

                    else:

                        # No permitir saltarse cuotas pendientes.
                        numeros_seleccionados = {
                            c.numero
                            for c in cuotas_seleccionadas
                        }

                        numeros_disponibles = [
                            c.numero
                            for c in cuotas_disponibles
                        ]

                        if numeros_seleccionados:

                            ultimo_numero = max(
                                numeros_seleccionados
                            )

                            cuotas_anteriores_pendientes = {
                                numero
                                for numero in numeros_disponibles
                                if numero < ultimo_numero
                            }

                            if not cuotas_anteriores_pendientes.issubset(
                                numeros_seleccionados
                            ):

                                formulario.add_error(
                                    None,
                                    (
                                        'Selecciona también las cuotas '
                                        'pendientes anteriores para no '
                                        'saltarte ninguna.'
                                    )
                                )

                        if not formulario.errors:
                            cuotas_destino.extend(cuotas_seleccionadas)

                # Si el dinero supera el pendiente actual,
                # debe seleccionarse al menos una cuota futura.
                if (
                    not formulario.errors
                    and incluir_siguientes
                    and monto_recibido > pendiente
                    and not ids_seleccionados
                ):

                    formulario.add_error(
                        None,
                        (
                            'Selecciona al menos una cuota futura '
                            'para distribuir el dinero adicional.'
                        )
                    )

                # Distribuir el dinero entre las cuotas autorizadas.
                if not formulario.errors:

                    fecha_hora = formulario.cleaned_data['fecha_hora']
                    medio_pago = formulario.cleaned_data['medio_pago']

                    monto_restante = monto_recibido
                    total_aplicado = 0
                    detalles_pagos = []

                    with transaction.atomic():

                        for cuota_destino in cuotas_destino:

                            if monto_restante <= 0:
                                break

                            abonado_destino = (
                                cuota_destino.pagos.aggregate(
                                    total=Sum('monto')
                                )['total'] or 0
                            )

                            pendiente_destino = (
                                cuota_destino.valor - abonado_destino
                            )

                            if pendiente_destino <= 0:

                                if cuota_destino.estado != 'pagada':
                                    cuota_destino.estado = 'pagada'
                                    cuota_destino.save(
                                        update_fields=['estado']
                                    )

                                continue

                            monto_aplicado = min(
                                monto_restante,
                                pendiente_destino
                            )

                            if monto_aplicado <= 0:
                                continue

                            # Registrar cada parte como un Pago independiente.
                            pago = Pago.objects.create(
                                cuota=cuota_destino,
                                monto=monto_aplicado,
                                fecha_hora=fecha_hora,
                                medio_pago=medio_pago
                            )

                            monto_restante -= monto_aplicado
                            total_aplicado += monto_aplicado

                            detalles_pagos.append({
                                'cuota': cuota_destino,
                                'monto': monto_aplicado,
                                'pago': pago,
                            })

                            nuevo_abonado = (
                                abonado_destino + monto_aplicado
                            )

                            if nuevo_abonado >= cuota_destino.valor:
                                cuota_destino.estado = 'pagada'
                                cuota_destino.save(
                                    update_fields=['estado']
                                )

                    # El dinero sobrante se devuelve como cambio.
                    cambio = max(monto_restante, 0)

                    # Verificar si todas las cuotas quedaron pagadas.
                    prestamo = cuota.prestamo

                    todas_pagadas = True

                    for cuota_revision in prestamo.cuotas.all():

                        total_cuota = (
                            cuota_revision.pagos.aggregate(
                                total=Sum('monto')
                            )['total'] or 0
                        )

                        if total_cuota < cuota_revision.valor:
                            todas_pagadas = False
                            break

                    if todas_pagadas and prestamo.activo:
                        prestamo.activo = False
                        prestamo.save(update_fields=['activo'])

                    return render(
                        request,
                        'prestamos/resultado_pago.html',
                        {
                            'cuota': cuota,
                            'prestamo': prestamo,
                            'monto_recibido': monto_recibido,
                            'total_aplicado': total_aplicado,
                            'cambio': cambio,
                            'detalles_pagos': detalles_pagos,
                        }
                    )

    else:
        formulario = PagoForm()

    # Mostrar nuevamente la pantalla de registro.
    return render(
        request,
        'prestamos/registrar_pago.html',
        {
            'cuota': cuota,
            'formulario': formulario,
            'abonado': abonado,
            'pendiente': pendiente,
            'cuotas_siguientes': cuotas_disponibles,
        }
    )

@login_required
def buscar_cuotas_prestamo(request):

    prestamo_id = request.GET.get('prestamo_id')

    if not prestamo_id:
        return JsonResponse([], safe=False)

    cuotas = Cuota.objects.filter(
        prestamo_id=prestamo_id
    ).prefetch_related(
        'pagos'
    ).order_by(
        'numero'
    )

    resultados = []

    for cuota in cuotas:

        abonado = sum(
            (pago.monto for pago in cuota.pagos.all()),
            Decimal('0.00')
        )

        pendiente = cuota.valor - abonado

        if pendiente > Decimal('0.00'):

            resultados.append({
                'id': cuota.id,
                'numero': cuota.numero,
                'fecha_cobro': cuota.fecha_cobro.strftime('%d/%m/%Y'),
                'valor': str(cuota.valor),
                'abonado': str(abonado),
                'pendiente': str(pendiente)
            })

    return JsonResponse(
        resultados,
        safe=False
    )

# ============================================================
# CONTABILIDAD DIARIA
# ============================================================

@login_required
def contabilidad(request):

    fecha = request.GET.get('fecha')

    if fecha:

        try:

            fecha_consulta = datetime.strptime(
                fecha,
                '%Y-%m-%d'
            ).date()

        except ValueError:

            fecha_consulta = timezone.localdate()

    else:

        fecha_consulta = timezone.localdate()

    pagos = (
        Pago.objects
        .filter(
            fecha_hora__date=fecha_consulta
        )
        .select_related(
            'cuota',
            'cuota__prestamo',
            'cuota__prestamo__cliente'
        )
        .order_by(
            'fecha_hora',
            'id'
        )
    )

    # ========================================================
    # Para saber si cada movimiento fue ABONO o PAGO COMPLETO
    # revisamos los pagos históricos de cada cuota.
    # ========================================================

    cuotas_ids = pagos.values_list(
        'cuota_id',
        flat=True
    )

    pagos_historicos = (
        Pago.objects
        .filter(
            cuota_id__in=cuotas_ids
        )
        .select_related(
            'cuota'
        )
        .order_by(
            'cuota_id',
            'fecha_hora',
            'id'
        )
    )

    acumulados = {}

    tipo_por_pago = {}

    for pago_historico in pagos_historicos:

        cuota_id = pago_historico.cuota_id

        if cuota_id not in acumulados:
            acumulados[cuota_id] = 0

        acumulados[cuota_id] += pago_historico.monto

        if acumulados[cuota_id] >= pago_historico.cuota.valor:

            tipo_por_pago[pago_historico.id] = 'completo'

        else:

            tipo_por_pago[pago_historico.id] = 'abono'

    # ========================================================
    # TOTALES DEL DÍA
    # ========================================================

    total_efectivo = 0
    total_nequi = 0

    pagos_resultado = []

    for pago in pagos:

        pago.tipo_pago = tipo_por_pago.get(
            pago.id,
            'abono'
        )

        if pago.medio_pago == 'efectivo':

            total_efectivo += pago.monto

        elif pago.medio_pago == 'nequi':

            total_nequi += pago.monto

        pagos_resultado.append(
            pago
        )

    total_recibido = (
        total_efectivo +
        total_nequi
    )

    return render(
        request,
        'prestamos/contabilidad.html',
        {
            'fecha_consulta': fecha_consulta,
            'pagos': pagos_resultado,
            'total_efectivo': total_efectivo,
            'total_nequi': total_nequi,
            'total_recibido': total_recibido,
        }
    )

# ============================================================
# CONTABILIDAD POR CLIENTE
# ============================================================

@login_required
def contabilidad_cliente(request):

    texto = request.GET.get(
        'q',
        ''
    ).strip()

    cliente_id = request.GET.get(
        'cliente'
    )

    prestamo_id = request.GET.get(
        'prestamo'
    )

    fecha_desde = request.GET.get(
        'desde'
    )

    fecha_hasta = request.GET.get(
        'hasta'
    )

    cliente_seleccionado = None
    prestamo_seleccionado = None

    prestamos_cliente = []

    clientes = Cliente.objects.none()

    # ========================================================
    # BUSCAR CLIENTES
    # ========================================================

    if texto:

        palabras = texto.split()

        consulta = Q()

        for palabra in palabras:

            consulta &= (
                Q(
                    nombre__icontains=palabra
                )
                |
                Q(
                    apellido__icontains=palabra
                )
            )

        clientes = (
            Cliente.objects
            .filter(consulta)
            .order_by(
                'nombre',
                'apellido'
            )
        )

    # ========================================================
    # SELECCIONAR CLIENTE
    # ========================================================

    if cliente_id:

        cliente_seleccionado = get_object_or_404(
            Cliente,
            id=cliente_id
        )

        prestamos_cliente = (
            Prestamo.objects
            .filter(
                cliente=cliente_seleccionado
            )
            .prefetch_related(
                'cuotas__pagos'
            )
            .order_by(
                '-fecha_prestamo',
                '-numero_prestamo'
            )
        )

    # ========================================================
    # SELECCIONAR PRÉSTAMO
    # ========================================================

    if prestamo_id:

        prestamo_seleccionado = get_object_or_404(
            Prestamo.objects
            .select_related('cliente')
            .prefetch_related(
                'cuotas__pagos'
            ),
            id=prestamo_id
        )

        cliente_seleccionado = (
            prestamo_seleccionado.cliente
        )

        prestamos_cliente = (
            Prestamo.objects
            .filter(
                cliente=cliente_seleccionado
            )
            .prefetch_related(
                'cuotas__pagos'
            )
            .order_by(
                '-fecha_prestamo',
                '-numero_prestamo'
            )
        )

        # ====================================================
        # RESUMEN COMPLETO DEL PRÉSTAMO
        # ====================================================

        total_planeado = 0
        total_recuperado = 0

        cuotas_pagadas = 0
        cuotas_abono = 0
        cuotas_pendientes = 0

        cuotas = prestamo_seleccionado.cuotas.all()

        for cuota in cuotas:

            total_planeado += cuota.valor

            abonado = sum(
                pago.monto
                for pago in cuota.pagos.all()
            )

            total_recuperado += abonado

            pendiente = cuota.valor - abonado

            if pendiente <= 0:

                cuotas_pagadas += 1

            elif abonado > 0:

                cuotas_abono += 1

            else:

                cuotas_pendientes += 1

        if prestamo_seleccionado.tipo_prestamo == 'solo_intereses':

            interes = total_planeado

        else:

            interes = (
                total_planeado -
                prestamo_seleccionado.monto
            )

        pendiente_total = (
            total_planeado -
            total_recuperado
        )

        if pendiente_total <= 0:

            estado_prestamo = 'pagado'

        elif total_recuperado > 0:

            estado_prestamo = 'abono'

        else:

            estado_prestamo = 'pendiente'

        prestamo_seleccionado.total_planeado = (
            total_planeado
        )

        prestamo_seleccionado.interes_calculado = (
            interes
        )

        prestamo_seleccionado.total_recuperado = (
            total_recuperado
        )

        prestamo_seleccionado.pendiente_calculado = max(
            pendiente_total,
            0
        )

        prestamo_seleccionado.cuotas_pagadas = (
            cuotas_pagadas
        )

        prestamo_seleccionado.cuotas_abono = (
            cuotas_abono
        )

        prestamo_seleccionado.cuotas_pendientes = (
            cuotas_pendientes
        )

        prestamo_seleccionado.estado_calculado = (
            estado_prestamo
        )

        # ====================================================
        # FECHA DESDE
        # Siempre es la fecha del préstamo.
        # ====================================================

        fecha_desde_obj = (
            prestamo_seleccionado.fecha_prestamo
        )

        # ====================================================
        # FECHA HASTA
        # Por defecto es hoy.
        # ====================================================

        fecha_hasta_obj = timezone.localdate()

        if fecha_hasta:

            try:

                fecha_hasta_obj = datetime.strptime(
                    fecha_hasta,
                    '%Y-%m-%d'
                ).date()

            except ValueError:

                fecha_hasta_obj = timezone.localdate()

        # ====================================================
        # Nunca permitimos que DESDE sea modificable.
        # Siempre usamos fecha del préstamo.
        # ====================================================

        if fecha_hasta_obj < fecha_desde_obj:

            fecha_hasta_obj = fecha_desde_obj

        # ====================================================
        # MOVIMIENTOS DEL PERÍODO
        # ====================================================

        pagos_todos = (
            Pago.objects
            .filter(
                cuota__prestamo=prestamo_seleccionado
            )
            .select_related(
                'cuota'
            )
            .order_by(
                'fecha_hora',
                'id'
            )
        )

        acumulados = {}

        tipo_por_pago = {}

        for pago_historico in pagos_todos:

            cuota_id = pago_historico.cuota_id

            if cuota_id not in acumulados:

                acumulados[cuota_id] = 0

            acumulados[cuota_id] += (
                pago_historico.monto
            )

            if (
                acumulados[cuota_id]
                >= pago_historico.cuota.valor
            ):

                tipo_por_pago[
                    pago_historico.id
                ] = 'completo'

            else:

                tipo_por_pago[
                    pago_historico.id
                ] = 'abono'

        # ====================================================
        # Ahora sí filtramos los movimientos por el período.
        # ====================================================

        pagos_periodo = (
            pagos_todos
            .filter(
                fecha_hora__date__gte=fecha_desde_obj,
                fecha_hora__date__lte=fecha_hasta_obj
            )
        )

        total_efectivo_periodo = 0
        total_nequi_periodo = 0

        pagos_resultado = []

        for pago in pagos_periodo:

            pago.tipo_pago_calculado = (
                tipo_por_pago.get(
                    pago.id,
                    'abono'
                )
            )

            if pago.medio_pago == 'efectivo':

                total_efectivo_periodo += (
                    pago.monto
                )

            elif pago.medio_pago == 'nequi':

                total_nequi_periodo += (
                    pago.monto
                )

            pagos_resultado.append(
                pago
            )

        total_recogido_periodo = (
            total_efectivo_periodo +
            total_nequi_periodo
        )

    else:

        fecha_desde_obj = None
        fecha_hasta_obj = None

        pagos_resultado = []

        total_efectivo_periodo = 0
        total_nequi_periodo = 0
        total_recogido_periodo = 0

    return render(
        request,
        'prestamos/contabilidad_cliente.html',
        {
            'busqueda': texto,
            'clientes': clientes,

            'cliente_seleccionado':
                cliente_seleccionado,

            'prestamos_cliente':
                prestamos_cliente,

            'prestamo_seleccionado':
                prestamo_seleccionado,

            'fecha_desde':
                fecha_desde_obj,

            'fecha_hasta':
                fecha_hasta_obj,

            'pagos':
                pagos_resultado,

            'total_efectivo_periodo':
                total_efectivo_periodo,

            'total_nequi_periodo':
                total_nequi_periodo,

            'total_recogido_periodo':
                total_recogido_periodo,
        }
    )
    

@login_required
def adelantar_pago(request):

    texto = request.GET.get(
        'q',
        ''
    ).strip()

    cliente_id = request.GET.get(
        'cliente'
    )

    prestamo_id = request.GET.get(
        'prestamo'
    )

    cliente_seleccionado = None
    prestamo_seleccionado = None
    cuota_siguiente = None

    clientes = Cliente.objects.none()
    prestamos_cliente = []

    abonado = Decimal('0.00')
    pendiente = Decimal('0.00')

    # ========================================================
    # BUSCAR CLIENTES
    # ========================================================

    if texto:

        palabras = texto.split()

        consulta = Q()

        for palabra in palabras:

            consulta &= (
                Q(nombre__icontains=palabra)
                |
                Q(apellido__icontains=palabra)
            )

        clientes = (
            Cliente.objects
            .filter(
                consulta,
                activo=True
            )
            .order_by(
                'nombre',
                'apellido'
            )
        )

    # ========================================================
    # SELECCIONAR CLIENTE
    # ========================================================

    if cliente_id:

        cliente_seleccionado = get_object_or_404(
            Cliente,
            id=cliente_id,
            activo=True
        )

    # ========================================================
    # SI SE SELECCIONA UN PRÉSTAMO, OBTENER SU CLIENTE
    # ========================================================

    if prestamo_id:

        prestamo_consultado = get_object_or_404(
            Prestamo.objects.select_related('cliente'),
            id=prestamo_id
        )

        cliente_seleccionado = (
            prestamo_consultado.cliente
        )

    # ========================================================
    # OBTENER PRÉSTAMOS CON SALDO PENDIENTE
    # ========================================================

    if cliente_seleccionado:

        prestamos = (
            Prestamo.objects
            .filter(
                cliente=cliente_seleccionado
            )
            .prefetch_related(
                'cuotas__pagos'
            )
            .order_by(
                '-fecha_prestamo',
                '-numero_prestamo'
            )
        )

        for prestamo in prestamos:

            cuotas_prestamo = sorted(
                prestamo.cuotas.all(),
                key=lambda cuota: cuota.numero
            )

            saldo_pendiente = Decimal('0.00')

            primera_cuota_pendiente = None

            # Revisar las cuotas en orden.
            for cuota in cuotas_prestamo:

                abonado_cuota = sum(
                    (
                        pago.monto
                        for pago in cuota.pagos.all()
                    ),
                    Decimal('0.00')
                )

                pendiente_cuota = (
                    cuota.valor - abonado_cuota
                )

                if pendiente_cuota > Decimal('0.00'):

                    saldo_pendiente += pendiente_cuota

                    cuota.abonado_calculado = (
                        abonado_cuota
                    )

                    cuota.pendiente_calculado = (
                        pendiente_cuota
                    )

                    # Guardar la primera cuota pendiente.
                    if primera_cuota_pendiente is None:

                        primera_cuota_pendiente = cuota

            # Mostrar solamente préstamos con deuda.
            if saldo_pendiente > Decimal('0.00'):

                prestamo.saldo_pendiente = (
                    saldo_pendiente
                )

                prestamos_cliente.append(
                    prestamo
                )

                # Identificar el préstamo seleccionado.
                if (
                    prestamo_id
                    and str(prestamo.id) == str(prestamo_id)
                ):

                    prestamo_seleccionado = prestamo

                    cuota_siguiente = (
                        primera_cuota_pendiente
                    )

        # ====================================================
        # DATOS DE LA CUOTA QUE SE VA A PAGAR
        # ====================================================

        if cuota_siguiente:

            abonado = cuota_siguiente.abonado_calculado

            pendiente = cuota_siguiente.pendiente_calculado

    return render(
        request,
        'prestamos/adelantar_pago.html',
        {
            'busqueda': texto,

            'clientes': clientes,

            'cliente_seleccionado':
                cliente_seleccionado,

            'prestamos_cliente':
                prestamos_cliente,

            'prestamo_seleccionado':
                prestamo_seleccionado,

            'cuota_siguiente':
                cuota_siguiente,

            'abonado':
                abonado,

            'pendiente':
                pendiente,
        }
    )