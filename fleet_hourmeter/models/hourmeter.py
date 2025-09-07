# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

class FleetVehicle(models.Model):
    _inherit = "fleet.vehicle"

    current_hourmeter = fields.Float(
        string="Horímetro atual (h)",
        compute="_compute_current_hourmeter",
        store=True,
        help="Última leitura de horímetro registrada para este equipamento."
    )
    hourmeter_count = fields.Integer(
        string="Lançamentos de horímetro",
        compute="_compute_hourmeter_count",
        help="Quantidade de lançamentos de horímetro deste veículo."
    )

    @api.depends('hourmeter_line_ids.value')
    def _compute_current_hourmeter(self):
        for rec in self:
            # pega o maior valor lançado
            if rec.hourmeter_line_ids:
                rec.current_hourmeter = max(rec.hourmeter_line_ids.mapped('value'))
            else:
                rec.current_hourmeter = 0.0

    def _compute_hourmeter_count(self):
        grouped = self.env['fleet.vehicle.hourmeter']._read_group(
            domain=[('vehicle_id', 'in', self.ids)],
            fields=['vehicle_id'],
            groupby=['vehicle_id'],
        )
        count_map = {g['vehicle_id'][0]: g['vehicle_id_count'] for g in grouped}
        for rec in self:
            rec.hourmeter_count = count_map.get(rec.id, 0)

    def action_open_hourmeter(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Lançamentos de Horímetro"),
            "res_model": "fleet.vehicle.hourmeter",
            "view_mode": "tree,form",
            "domain": [("vehicle_id", "=", self.id)],
            "context": {"default_vehicle_id": self.id},
        }

class FleetVehicleHourmeter(models.Model):
    _name = "fleet.vehicle.hourmeter"
    _description = "Lançamento de Horímetro"
    _order = "date desc, id desc"

    vehicle_id = fields.Many2one(
        "fleet.vehicle",
        string="Equipamento/Veículo",
        required=True,
        ondelete="cascade",
        index=True,
    )
    date = fields.Datetime(
        string="Data",
        default=lambda self: fields.Datetime.now(),
        required=True,
    )
    value = fields.Float(
        string="Horímetro (h)",
        required=True,
        digits=(16, 2),
        help="Total acumulado de horas no momento da leitura (não é parcial).",
    )
    notes = fields.Char(string="Observações")

    _sql_constraints = [
        ('value_non_negative', 'CHECK(value >= 0)',
         'O valor do horímetro deve ser >= 0.'),
    ]

    @api.constrains('value', 'vehicle_id')
    def _check_monotonic_increase(self):
        for rec in self:
            if not rec.vehicle_id or rec.value is None:
                continue
            # valor máximo anterior (excluindo o próprio registro)
            domain = [
                ('vehicle_id', '=', rec.vehicle_id.id),
                ('id', '!=', rec.id),
            ]
            last = self.search(domain, order="value desc", limit=1)
            last_value = last.value if last else 0.0
            if rec.value < last_value:
                raise ValidationError(_(
                    "O valor do horímetro (%s h) não pode ser menor que o último registrado (%s h)."
                ) % (rec.value, last_value))

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        # dispara recompute do vehicle
        records.mapped('vehicle_id')._compute_current_hourmeter()
        records.mapped('vehicle_id')._compute_hourmeter_count()
        return records

    def write(self, vals):
        res = super().write(vals)
        self.mapped('vehicle_id')._compute_current_hourmeter()
        self.mapped('vehicle_id')._compute_hourmeter_count()
        return res

    def unlink(self):
        vehicles = self.mapped('vehicle_id')
        res = super().unlink()
        vehicles._compute_current_hourmeter()
        vehicles._compute_hourmeter_count()
        return res

    def name_get(self):
        result = []
        for rec in self:
            display = "%s - %0.2f h" % (rec.date and fields.Datetime.to_string(rec.date), rec.value)
            result.append((rec.id, display))
        return result

# One2many no veículo (definido no final para evitar ordem de carregamento)
FleetVehicle.hourmeter_line_ids = fields.One2many(
    comodel_name="fleet.vehicle.hourmeter",
    inverse_name="vehicle_id",
    string="Lançamentos de Horímetro",
)
