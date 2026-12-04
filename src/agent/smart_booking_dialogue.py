"""WP6 – extension prudente de BookingDialogue pour les préférences horaires.

BookingDialogue conserve toutes les transitions, confirmations et écritures.
Seule l'étape de RECHERCHE des créneaux est spécialisée.
"""
from __future__ import annotations
from dataclasses import dataclass, field
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from src.agent.conversation_state import _norm

from src.agent.booking_dialogue import BookingDialogue, _date_orale, _heure_orale
from src.agent.calendar_tools import chercher_creneaux
from src.agent.conversation_state import CalendarPreferences
from src.agent.availability_followup import (
    parse_availability_followup, make_window, choose_offered_day,
)
from src.storage.availability import rechercher_creneaux
from src.storage.center_closures import consulter_ouverture_centre


@dataclass
class SmartBookingDialogue(BookingDialogue):
    preferences: CalendarPreferences = field(default_factory=CalendarPreferences)
    _relative_window: tuple[date, date] | None = field(default=None, init=False)
    _relative_anchor: date | None = field(default=None, init=False)
    _relative_exam_id: str | None = field(default=None, init=False)
    _offered_days: tuple[date, ...] = field(default=(), init=False)
    _last_shown_days: tuple[date, ...] = field(default=(), init=False)
    _last_no_slots_date: str | None = field(default=None, init=False)
    _rejected_week_slots: set[str] = field(default_factory=set, init=False)

    def _clear_relative_calendar(self):
        self._relative_window = None
        self._relative_anchor = None
        self._relative_exam_id = None
        self._offered_days = ()
        self._last_shown_days = ()
        self._last_no_slots_date = None

    @staticmethod
    def _today_tunis():
        return datetime.now(ZoneInfo('Africa/Tunis')).date()

    def _calendar_followup(self, texte):
        """Propose verified slots/days; never call booking_function or select a slot."""
        if self.memoire.booking_state != 'EXAM_CONFIRMED' or not self.memoire.exam_id:
            self._clear_relative_calendar()
            return None
        if self._relative_exam_id != self.memoire.exam_id:
            self._clear_relative_calendar()
            self._relative_exam_id = self.memoire.exam_id
        request = parse_availability_followup(texte)
        if request is None:
            if self._offered_days:
                recognized, chosen = choose_offered_day(texte, self._offered_days)
                if recognized:
                    if chosen is None:
                        return self._rep('DATE_PREFERENCE_REQUIRED',
                            'Pouvez-vous préciser la date complète parmi les jours proposés ?')
                    self._clear_relative_calendar()
                    self._relative_exam_id = self.memoire.exam_id
                    self.memoire.date = chosen.isoformat()
                    self.memoire.time = None
                    self.memoire.slot_id = None
                    self.preferences.date = self.memoire.date
                    self.preferences.week_scope = None
                    self.creneaux_proposes.clear()
                    return self._rechercher()
            # An explicit new date/week or rejection starts a different search.
            # Do not erase the range for ordinary slot choices or confirmations.
            from src.agent.booking_dialogue import _date_preferee, _demande_autre_date, _periode_semaine, _sans_preference
            if (self._relative_window is not None or self._last_no_slots_date is not None):
                if (_date_preferee(texte) or _demande_autre_date(texte)
                        or _periode_semaine(texte) or _sans_preference(texte)):
                    self._clear_relative_calendar()
                    self._relative_exam_id = self.memoire.exam_id
            return None
        # Preserve the existing first-slot implementation for unconstrained requests.
        if (request.relation == 'REPEAT' and request.mode == 'first'
                and self._relative_window is None
                and not (self.memoire.date and self._last_no_slots_date == self.memoire.date)):
            return None
        # A plain request with no temporal context keeps the historical behaviour
        # (including week preferences and the existing calendar implementation).
        if (request.relation == 'REPEAT' and self._relative_window is None
                and not self.memoire.date):
            if request.mode == 'days':
                # Keep the existing current-week interpretation without an anchor.
                return None
            return self._rechercher()
        anchor = self._relative_anchor
        if self.memoire.date:
            try:
                anchor = date.fromisoformat(self.memoire.date)
            except (TypeError, ValueError):
                pass
        failed = bool(self.memoire.date and self._last_no_slots_date == self.memoire.date and not self.creneaux_proposes)
        try:
            start, end, reference = make_window(
                request, self._today_tunis(), anchor=anchor,
                previous=self._relative_window, offered_days=self._last_shown_days,
                failed_date=failed,
            )
        except (ValueError, OverflowError):
            self.creneaux_proposes.clear()
            self._offered_days = ()
            self._last_shown_days = ()
            self.memoire.time = None
            self.memoire.slot_id = None
            return self._rep('DATE_PREFERENCE_REQUIRED',
                'Pouvez-vous préciser la date complète de référence (jour, mois et si nécessaire année) ?')
        self._relative_exam_id = self.memoire.exam_id
        self._relative_window = (start, end)
        self._last_no_slots_date = None
        self._relative_anchor = reference
        self._offered_days = ()
        self._last_shown_days = ()
        self.memoire.date = None
        self.memoire.time = None
        self.memoire.slot_id = None
        self.preferences.date = None
        self.preferences.week_scope = None
        self.creneaux_proposes.clear()
        if end < start:
            return self._rep('NO_SLOTS', 'Il ne reste pas de date future dans cet intervalle. Quelle autre date souhaitez-vous ?')

        limit = 1 if request.mode == 'first' else 3
        slots = []
        # With no extra preferences, use the existing single range query.
        # This uses the same resource and closure checks as standard availability.
        if not self.preferences.active:
            candidates = rechercher_creneaux(self.memoire.exam_id,
                date_min=start.isoformat(), limite=10000 if request.mode == 'days' else limit)
            seen = set()
            for slot in candidates:
                if not start.isoformat() <= str(slot['slot_date']) <= end.isoformat():
                    continue
                if request.mode == 'days' and slot['slot_date'] in seen:
                    continue
                seen.add(slot['slot_date'])
                slots.append(slot)
                if len(slots) >= limit:
                    break
        else:
            # Preserve existing period/hour/exclusion semantics via the calendar tool.
            # Search at most 30 days; stop as soon as sufficient results are found.
            day = start
            while day <= end and len(slots) < limit:
                if day.weekday() not in self.preferences.excluded_weekdays:
                    result = chercher_creneaux(self.memoire.exam_id, date=day.isoformat(),
                        periode=self.preferences.periode, apres=self.preferences.apres,
                        avant=self.preferences.avant,
                        limite=1 if request.mode == 'days' else limit-len(slots),
                        excluded_weekdays=self.preferences.excluded_weekdays, week_scope=None)
                    if result.get('status') == 'SLOTS_FOUND':
                        matching = [s for s in result.get('slots', []) if s['slot_date'] == day.isoformat()]
                        slots.extend(matching[:1 if request.mode == 'days' else limit-len(slots)])
                day += timedelta(days=1)
        if not slots:
            return self._rep('NO_SLOTS',
                f"Je ne trouve pas de créneau correspondant entre le {_date_orale(start.isoformat())} "
                f"et le {_date_orale(end.isoformat())}. Souhaitez-vous une autre période ?")
        self._last_shown_days = tuple(sorted({date.fromisoformat(s['slot_date']) for s in slots}))
        if request.mode == 'days':
            self._offered_days = self._last_shown_days
            return self._rep('DAYS_PROPOSED',
                'Pour votre examen, des créneaux sont disponibles le ' +
                '; le '.join(_date_orale(d.isoformat()) for d in self._offered_days) +
                '. Quel jour vous conviendrait ?',
                dates=[d.isoformat() for d in self._offered_days])
        self.creneaux_proposes = slots
        options = [f"le {_date_orale(s['slot_date'])} à {_heure_orale(s['slot_time'])}" for s in slots]
        if len(slots) == 1:
            answer = f"Je peux vous proposer {options[0]}. Cet horaire vous convient-il ?"
        else:
            answer = 'Je peux vous proposer : ' + '; '.join(options) + '. Quel créneau vous conviendrait ?'
        return self._rep('SLOTS_PROPOSED', answer, slots=slots)

    @staticmethod
    def _refus_global_creneaux(texte):
        """Refus de TOUTES les options, et non un simple 'non' ambigu."""
        n = _norm(texte)
        return bool(re.search(
            r"\b(?:aucun(?:e)?(?: de ces| des)? (?:creneaux|horaires|options)"
            r"|aucun ne me convient|aucun de ces (?:creneaux|horaires) ne me convient"
            r"|(?:ces|les) (?:creneaux|horaires) ne me conviennent pas"
            r"|pas (?:ces|de ces) (?:creneaux|horaires)"
            r"|ni l un ni l autre|ni le premier ni le deuxieme"
            r"|je prefere (?:une autre date|un autre jour|d autres horaires))\b",
            n,
        ))

    def _repartir_apres_refus(self):
        """Annule la sélection en mémoire, sans écriture SQL ni perte d'examen."""
        if self.memoire.booking_state in {"SLOT_SELECTED", "AWAITING_CONFIRMATION"}:
            self.memoire._invalider_creneau()
        else:
            self.memoire.slot_id = None
        self.memoire.date = None
        self.memoire.time = None
        self.creneaux_proposes.clear()
        # Éviter de conserver un ancien jour ou un ancien filtre de semaine,
        # faute de quoi le prochain tour pourrait reproposer les mêmes horaires.
        self.preferences = CalendarPreferences()
        self._clear_relative_calendar()
        return self._rep(
            "DATE_PREFERENCE_REQUIRED",
            "D'accord, aucun de ces créneaux ne vous convient. "
            "Préférez-vous une autre journée, la semaine prochaine "
            "ou une plage horaire particulière ? Je n'ai rien réservé.",
        )

    # MEDCALL_WP5_WP6_FINAL_FIX_20261119
    def _corriger_lateralite_avant_confirmation(self, texte):
        """Corrige seulement droite/gauche; revalide le nouvel examen via WP4.

        Si l'examen corrigé est absent ou ambigu, demande un nouvel examen
        sans conserver une latéralité erronée. Ne réserve jamais de créneau.
        """
        n = _norm(texte)
        if self.memoire.booking_state != 'EXAM_TO_CONFIRM':
            return None
        if not re.search(r"\b(?:non|pardon|excusez moi|je voulais|plutot|en fait)\b", n):
            return None
        sides = set()
        if re.search(r"\b(?:droit|droite)\b", n): sides.add('droite')
        if re.search(r"\b(?:gauche)\b", n): sides.add('gauche')
        if len(sides) != 1:
            return None
        side = sides.pop()
        old_side = getattr(self.memoire, 'laterality', None)
        if side == old_side:
            return None
        modality = getattr(self.memoire, 'modality', None)
        anatomy = getattr(self.memoire, 'anatomy', None)
        if not modality or not anatomy:
            return None
        from src.exams.matcher import rechercher_examen_par_entites
        entities = {"modality": modality, "anatomy": anatomy, "laterality": side,
                    "date": None, "time": None}
        query = f"{modality} du {anatomy} {side}"
        result = rechercher_examen_par_entites(entities, question=query)
        if result.get('status') != 'PENDING_CONFIRMATION' or not result.get('exam'):
            # Ne pas prétendre avoir validé une correction ambiguë.
            return self._rep('NEED_CLARIFICATION',
                'Je n’ai pas pu confirmer cette correction dans le catalogue. '
                'Pouvez-vous préciser le nom complet de l’examen sur votre ordonnance ?')
        exam = result['exam']
        self.creneaux_proposes.clear()
        self.preferences = CalendarPreferences()
        self.memoire.date = None
        self.memoire.time = None
        self.memoire.laterality = side
        self.memoire.set_exam(exam['exam_id'], exam['nom_examen'])
        return self._rep('EXAM_TO_CONFIRM',
            f"D'accord, vous souhaitez {self.memoire.exam_name}. C'est bien cela ?")


    # MEDCALL_BOOKING_FLUIDITY_V2

    @staticmethod
    def _demande_premier_creneau(texte):
        n = _norm(texte)
        n = re.sub(r"[^a-z0-9\s]", " ", n)
        n = " ".join(n.split())

        return bool(re.fullmatch(
            r"(?:(?:je voudrais|je souhaite|je veux|"
            r"donnez moi|donne moi|proposez moi|"
            r"propose moi|quel est|je prefere|"
            r"pouvez vous me proposer)\s+)?"
            r"(?:(?:le|la)\s+)?"
            r"(?:premier creneau|premier rendez vous|"
            r"premiere disponibilite|rendez vous le plus proche|rendez vous le plus tot possible|creneau le plus proche|creneau le plus tot possible)"
            r"(?: disponible)?"
            r"(?: merci| s il vous plait)?",
            n
        ))

    def _rechercher_premier(self):

        result = chercher_creneaux(
            self.memoire.exam_id,
            date=self.memoire.date or self.preferences.date,
            periode=self.preferences.periode,
            apres=self.preferences.apres,
            avant=self.preferences.avant,
            limite=1,
            excluded_weekdays=self.preferences.excluded_weekdays,
            week_scope=self.preferences.week_scope,
        )

        self.creneaux_proposes = (
            result.get("slots") or []
        )[:1]

        if (
            result.get("status") != "SLOTS_FOUND"
            or not self.creneaux_proposes
        ):
            self.creneaux_proposes = []

            return self._rep(
                "NO_SLOTS",
                "Je ne trouve aucun cr\u00e9neau disponible. "
                "Souhaitez-vous une autre date ?"
            )

        slot = self.creneaux_proposes[0]

        return self._rep(
            "SLOTS_PROPOSED",
            f"Le premier cr\u00e9neau disponible est le "
            f"{_date_orale(slot['slot_date'])} "
            f"\u00e0 {_heure_orale(slot['slot_time'])}. "
            "Est-ce que cela vous convient ?",
            slots=self.creneaux_proposes
        )


    def repondre(self, texte):
        from src.agent.conversation_v3 import correction_context, keyboard_name_request
        if self.memoire.booking_state == "SLOT_SELECTED" and keyboard_name_request(texte):
            return super().repondre(texte)
        if correction_context(texte, self):
            return super().repondre(texte)
        from src.agent.conversation_v3 import split_exam_confirmation, week_preference, weekday_reference, norm, apply_week_preference, period_preference
        from src.agent.conversation_v3 import calendar_text, day_ordinal, simple_calendar_reply, offered_weekday_reply, current_offered_days
        # Resolve ranks only against days actually displayed for this exam.
        # Read-only: the response names the chosen day before the patient chooses a slot.
        if self.memoire.booking_state == 'EXAM_CONFIRMED' and self.memoire.exam_id:
            days = current_offered_days(self)
            canonical_day = offered_weekday_reply(texte) if days else None
            if canonical_day is not None:
                # Bind the chosen weekday to the actual dates offered for this exam.
                from src.agent.conversation_v3 import DAYS
                from src.agent.booking_dialogue import _extraire_heure_demandee
                weekday, _, moment = canonical_day.partition(' ')
                matches = [d for d in days if d.weekday() == DAYS.index(weekday) and d >= self._today_tunis()]
                if len(matches) != 1:
                    return self._rep('DATE_PREFERENCE_REQUIRED',
                        'Ce jour ne figure pas de façon unique parmi les disponibilités proposées. Quel jour ou quelle date souhaitez-vous ?')
                chosen = matches[0]
                self._clear_relative_calendar()
                self._relative_exam_id = self.memoire.exam_id
                self.memoire._invalider_creneau()
                self.memoire.date = self.preferences.date = chosen.isoformat()
                # Keep the week scope so rejecting these slots still searches
                # the remaining days of the same week (V4 behaviour).
                self.memoire.time = _extraire_heure_demandee(canonical_day)
                if self.memoire.time:
                    self.preferences.periode = self.preferences.apres = self.preferences.avant = None
                elif moment:
                    self.preferences.update(moment)
                self.creneaux_proposes.clear()
                return self._rechercher()
            index = day_ordinal(texte)
            if days and index is not None:
                if index >= len(days) or days[index] < self._today_tunis():
                    return self._rep('DATE_PREFERENCE_REQUIRED', 'Ce jour ne figure pas parmi les disponibilités actuelles. Quel jour souhaitez-vous ?')
                chosen = days[index]
                self._clear_relative_calendar()
                self._relative_exam_id = self.memoire.exam_id
                self.memoire._invalider_creneau()
                self.memoire.date = self.preferences.date = chosen.isoformat()
                self.memoire.time = None
                self.preferences.week_scope = None
                self.creneaux_proposes.clear()
                result = self._rechercher()
                day_label = _date_orale(chosen.isoformat())
                if day_label not in result['answer']:
                    result['answer'] = 'Vous avez choisi le ' + day_label + '. ' + result['answer']
                return result
            if calendar_text(texte) != norm(texte) and simple_calendar_reply(texte, len(self.creneaux_proposes), len(days)):
                texte = calendar_text(texte)
        # Narrow an already selected date by period, without dropping the patient name.
        period = period_preference(texte)
        if (period and self.memoire.booking_state == 'EXAM_CONFIRMED'
                and self.memoire.exam_id and self.memoire.date
                and (self.creneaux_proposes or getattr(self, '_v7_reuse_name', False))):
            self.preferences.update(period)
            self.preferences.date = self.memoire.date
            self.memoire.time = None
            self.creneaux_proposes.clear()
            return self._rechercher()
        import os
        if os.getenv("MEDCALL_CONVERSATION_V4") == "1" and self.memoire.booking_state == "EXAM_CONFIRMED" and self.preferences.week_scope and self._offered_days:
            t = norm(texte)
            # Offered day + optional period/hour. Resolve relative to offered week, not today.
            m = re.fullmatch(r"(?:(?:je prefere|je voudrais|je choisis|je veux) )?(?:le )?(lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)(?: ((?:l )?apres midi|(?:le )?matin|a \d{1,2} (?:h|heures?)(?: \d{1,2})?))?", t)
            if m:
                from src.agent.conversation_v3 import DAYS
                from src.agent.booking_dialogue import _extraire_heure_demandee
                matches = [d for d in self._offered_days if d.weekday() == DAYS.index(m[1])]
                if len(matches) != 1:
                    return self._rep('DATE_PREFERENCE_REQUIRED', 'Ce jour ne figure pas parmi les disponibilités proposées. Quel autre jour souhaitez-vous ?')
                self.preferences.update(m[2] or '')
                self.memoire.date = self.preferences.date = matches[0].isoformat()
                self.memoire.time = _extraire_heure_demandee(texte)
                self.memoire.slot_id = None
                self._offered_days = ()
                self.creneaux_proposes.clear()
                return self._rechercher()
        if self.memoire.booking_state == "IDLE":
            self._rejected_week_slots.clear()
        # A strict affirmative + week/exclusion request confirms ONLY the exam.
        if self.memoire.booking_state == "EXAM_TO_CONFIRM" and self.memoire.exam_id:
            preference = split_exam_confirmation(texte)
            if preference:
                self.memoire.confirm_exam()
                self._rejected_week_slots.clear()
                apply_week_preference(self.preferences, preference)
                self.memoire.date = None
                self.memoire.time = None
                self.creneaux_proposes.clear()
                self._clear_relative_calendar()
                return self._rechercher()
        if self.memoire.booking_state == "EXAM_CONFIRMED" and self.memoire.exam_id:
            from src.agent.conversation_v3 import weekday_with_hour
            recognized, day, hour = weekday_with_hour(texte, self._today_tunis())
            if not recognized:
                recognized, day = weekday_reference(texte, self._today_tunis())
                hour = None
            if recognized:
                if day is None or day < self._today_tunis():
                    return self._rep("DATE_CLARIFICATION_REQUIRED", "Le jour et la date ne correspondent pas, ou la date est passée. Quelle date souhaitez-vous ?")
                self._clear_relative_calendar()
                self._rejected_week_slots.clear()
                self.memoire._invalider_creneau()
                self.memoire.date = self.preferences.date = day.isoformat()
                self.memoire.time = hour
                self.preferences.week_scope = None
                if hour:
                    self.preferences.periode = self.preferences.apres = self.preferences.avant = None
                self.creneaux_proposes.clear()
                return self._rechercher()
            if (week_preference(texte) and
                    (os.getenv("MEDCALL_CONVERSATION_V4") == "1" or re.search(r"\b(?:sauf|excepte|hormis|matin|apres midi)\b", norm(texte))
                     or self.preferences.excluded_weekdays or self.preferences.periode
                     or self.preferences.apres or self.preferences.avant)):
                self._rejected_week_slots.clear()
                apply_week_preference(self.preferences, texte)
                self.memoire.date = None
                self.memoire.time = None
                self.creneaux_proposes.clear()
                self._clear_relative_calendar()
                return self._rechercher()
            if self.preferences.week_scope and re.fullmatch(r"(?:je prefere |plutot |si possible )?(?:l apres midi|apres midi|le matin|matin)", norm(texte)):
                self._rejected_week_slots.clear()
                self.preferences.update(texte)
                if os.getenv("MEDCALL_CONVERSATION_V4") != "1":
                    self.memoire.date = None
                self.memoire.time = None
                self.creneaux_proposes.clear()
                return self._rechercher()
            # After a rejection, propose different slots in the SAME filtered week.
            # The broader historic refusal handler stays unchanged for other requests.
            if (self.preferences.week_scope and self.creneaux_proposes and
                    re.fullmatch(r"(?:aucun(?: de ces| des)?(?: creneaux| horaires| options)? ne me convient|ces (?:creneaux|horaires) ne me conviennent pas|pas ces horaires)", norm(texte))):
                self._rejected_week_slots.update(str(slot['slot_id']) for slot in self.creneaux_proposes)
                self.memoire.date = None
                self.memoire.time = None
                self.memoire.slot_id = None
                self.creneaux_proposes.clear()
                return self._rechercher()
        # MEDCALL_RELATIVE_CALENDAR_V1: only in the confirmed-exam search phase.
        if isinstance(texte, str) and texte.strip():
            followup = self._calendar_followup(texte)
            if followup is not None:
                return followup

        if (
            isinstance(texte, str)
            and self.memoire.booking_state == "EXAM_CONFIRMED"
            and self.memoire.exam_id
            and self._demande_premier_creneau(texte)
        ):
            return self._rechercher_premier()


        # Correction de latéralité prioritaire sur « non » qui réinitialise l'examen.
        if isinstance(texte, str):
            correction = self._corriger_lateralite_avant_confirmation(texte)
            if correction is not None:
                return correction
        # Le refus global des créneaux doit être prioritaire sur le parseur
        # d'heure, la confirmation, et les réponses ambiguës de BookingDialogue.
        # Ne s'applique qu'après une réelle proposition de créneaux.
        if (isinstance(texte, str)
                and self.creneaux_proposes
                and self.memoire.booking_state in {"EXAM_CONFIRMED", "SLOT_SELECTED", "AWAITING_CONFIRMATION"}
                and self._refus_global_creneaux(texte)):
            return self._repartir_apres_refus()

        # Les préférences ne changent pas une confirmation en accord implicite.
        if isinstance(texte, str) and texte.strip():
            n = _norm(texte)
            if re.search(r'\b(?:autre date|autre jour|changer de date)\b', n):
                self.preferences.date = None
            if re.search(r'\b(?:sans preference|pas de preference|n importe quand)\b', n):
                self.preferences = CalendarPreferences()
            else:
                self.preferences.update(texte)
            # Correction des préférences APRÈS confirmation de l'examen.
            # Ne pas faire interpréter « sauf samedi » comme un choix de date
            # par le gestionnaire de dialogue historique.
            if (self.memoire.booking_state == 'EXAM_CONFIRMED'
                    and self.memoire.exam_id
                    and re.search(r'\b(?:sauf|excepte|hormis|pas|eviter|exclure|reste de la semaine|cette semaine)\b', n)
                    and (self.preferences.excluded_weekdays or self.preferences.week_scope)):
                self.memoire.date = None if self.preferences.week_scope else self.memoire.date
                self.memoire.time = None
                self.creneaux_proposes.clear()
                return self._rechercher()
            if (n in {'je sais pas', 'je ne sais pas', 'aucune idee'}
                    and self.memoire.booking_state not in {'AWAITING_CONFIRMATION', 'EXAM_TO_CONFIRM'}):
                return self._rep('NEED_CLARIFICATION',
                    'Vous pouvez me donner le nom de l’examen ou préciser la région du corps. '
                    'Si vous n’êtes pas sûr, je peux vous orienter vers le secrétariat.')
        # Après une proposition UNIQUE, « oui » signifie « je choisis cet horaire »,
        # pas « je confirme définitivement la réservation ».
        if (self.memoire.booking_state == 'EXAM_CONFIRMED'
                and len(self.creneaux_proposes) == 1):
            from src.agent.booking_dialogue import _oui
            accord_creneau = bool(re.fullmatch(
                r'(?:oui[ ,]+)?(?:cet horaire|ce creneau|ca|cela) me convient[ .!]*',
                _norm(texte).replace('’', ' ')
            ))
            from src.agent.confirmation import decision_confirmation
            if (_oui(texte) or accord_creneau or
                    decision_confirmation(texte, "exam") == "YES"):
                choisi = self.creneaux_proposes[0]
                self.memoire.select_slot(
                    choisi['slot_id'], choisi['slot_date'], choisi['slot_time']
                )
                return self._rep('PATIENT_NAME_REQUIRED',
                                 'Très bien. À quel prénom et nom souhaitez-vous réserver ?')
        resultat = super().repondre(texte)
        # Le parseur temporel historique peut interpréter « pas avant 15 h »
        # comme une heure exacte (15:00). Cette mention est pourtant une borne.
        # À la première identification d'examen, retirer uniquement cette heure
        # inférée : la préférence minimale reste dans self.preferences.
        # Ne jamais toucher à un créneau sélectionné ni à une confirmation.
        if (resultat.get('status') == 'EXAM_TO_CONFIRM'
                and self.preferences.active
                and self.memoire.time is not None
                and self.memoire.time in {self.preferences.apres, self.preferences.avant}):
            self.memoire.time = None
        return resultat

    def _explain_no_slots(self, result):
        date_demandee = self.memoire.date
        if (self.memoire.booking_state != 'EXAM_CONFIRMED' or not self.memoire.exam_id
                or not date_demandee or self.preferences.week_scope
                or result.get('status') not in {'NO_SLOTS_ON_DATE', 'NO_SLOTS', 'CENTER_CLOSED'}):
            self._last_no_slots_date = None
            return result
        self._relative_exam_id = self.memoire.exam_id
        self._last_no_slots_date = date_demandee
        # Never claim a holiday or closure unless the actual calendar confirms it.
        ouverture = consulter_ouverture_centre(date_demandee)
        if ouverture.get('status') != 'CENTER_CLOSED':
            return result
        self.memoire.time = None
        self.creneaux_proposes.clear()
        reason = str(ouverture.get('reason') or '').strip()
        detail = f" ({reason})" if reason else ''
        return self._rep('NO_SLOTS_ON_DATE',
            f"Le centre est fermé le {_date_orale(date_demandee)}{detail}. "
            "Souhaitez-vous connaître les disponibilités après cette date ?")

    def _rechercher(self):
        import os
        v4 = os.getenv("MEDCALL_CONVERSATION_V4") == "1"
        if not self.memoire.exam_id or (not self.preferences.active and not (v4 and self.memoire.date)):
            return self._explain_no_slots(super()._rechercher())
        if os.getenv("MEDCALL_CONVERSATION_V4") == "1" and self.preferences.week_scope and not self.memoire.date:
            today = self._today_tunis()
            start = today + timedelta(days=7-today.weekday()) if self.preferences.week_scope == 'NEXT_WEEK' else today
            end = start + timedelta(days=6-start.weekday())
            days = []
            day = start
            while day <= end:
                if day.weekday() not in self.preferences.excluded_weekdays:
                    result = chercher_creneaux(self.memoire.exam_id, date=day.isoformat(), periode=self.preferences.periode, apres=self.preferences.apres, avant=self.preferences.avant, limite=1, excluded_slot_ids=self._rejected_week_slots)
                    if result.get('slots'):
                        days.append(day)
                day += timedelta(days=1)
            self._relative_exam_id = self.memoire.exam_id
            self._offered_days = self._last_shown_days = tuple(days)
            self.memoire.time = None
            self.memoire.slot_id = None
            self.creneaux_proposes.clear()
            if not days:
                return self._rep('NO_SLOTS', 'Aucune disponibilité ne correspond à cette semaine. Quelle autre période souhaitez-vous ?')
            from src.agent.conversation_v3 import compact_days
            return self._rep('DAYS_PROPOSED', 'Nous avons des disponibilités ' + compact_days(days) + '. Quel jour vous conviendrait ?', dates=[d.isoformat() for d in days])
        # La date du dialogue prévaut sur celle extraite du premier message.
        if not self.memoire.date and self.preferences.date and not self.preferences.week_scope:
            self.memoire.date = self.preferences.date
        # Une heure précise demandée doit primer sur les filtres de période.
        heure_precise = getattr(self.memoire, 'time', None)
        rejected = ({"excluded_slot_ids": self._rejected_week_slots}
                    if self.preferences.week_scope and self._rejected_week_slots else {})
        result = chercher_creneaux(
            self.memoire.exam_id, date=self.memoire.date,
            periode=self.preferences.periode,
            apres=heure_precise or self.preferences.apres,
            avant=heure_precise or self.preferences.avant,
            limite=10 if os.getenv("MEDCALL_CONVERSATION_V4") == "1" and self.memoire.date else 3,
            excluded_weekdays=self.preferences.excluded_weekdays,
            week_scope=self.preferences.week_scope,
            **rejected,
        )
        if (os.getenv("MEDCALL_CONVERSATION_V4") == "1" and self.memoire.date and heure_precise and not result.get('slots')):
            self.memoire.time = None
            alternatives = self._rechercher()
            alternatives['answer'] = f"{_heure_orale(heure_precise)} n'est pas disponible. " + alternatives['answer']
            return alternatives
        self.creneaux_proposes = result.get('slots', [])
        print('[CALENDAR TOOL]', result['status'], '| filtres:',
              self.preferences.periode, self.preferences.apres,
              self.preferences.avant, '| exclusions:', sorted(self.preferences.excluded_weekdays),
              '| semaine:', self.preferences.week_scope, '| date:', self.memoire.date)
        if result['status'] != 'SLOTS_FOUND':
            return self._explain_no_slots(self._rep('NO_SLOTS_ON_DATE' if self.memoire.date else 'NO_SLOTS',
                             "Je ne trouve aucun créneau correspondant à ces préférences. "
                             "Souhaitez-vous essayer une autre date ou un autre horaire ?"))
        self._last_no_slots_date = None
        if os.getenv("MEDCALL_CONVERSATION_V4") == "1" and self.memoire.date:
            times = [_heure_orale(c['slot_time']) for c in self.creneaux_proposes]
            if heure_precise and len(times) == 1:
                # The exact requested slot has been verified, but no appointment is written.
                c = self.creneaux_proposes[0]
                self.memoire.select_slot(c['slot_id'], c['slot_date'], c['slot_time'])
                return self._rep('PATIENT_NAME_REQUIRED', f"Le {_date_orale(c['slot_date'])} à {times[0]} est disponible. Puis-je avoir votre nom et prénom ? Vous pouvez aussi les saisir au clavier.")
            if len(times)==1:
                return self._rep('SLOTS_PROPOSED', f"Un créneau est disponible le {_date_orale(self.memoire.date)} à {times[0]}. Cela vous convient-il ?", slots=self.creneaux_proposes)
            return self._rep('SLOTS_PROPOSED', f"Le {_date_orale(self.memoire.date)}, je peux vous proposer " + ' ou '.join(times) + '. Quel horaire vous convient ?', slots=self.creneaux_proposes)
        options = [f"le {_date_orale(c['slot_date'])} à {_heure_orale(c['slot_time'])}"
                   for c in self.creneaux_proposes]
        if len(options) == 1:
            # Un seul choix : pas de « premier/deuxième » fictif.
            # L'accord ci-dessous sélectionne le créneau, mais ne réserve rien :
            # le nom du patient et la confirmation finale restent obligatoires.
            question = (f"J'ai trouvé un seul créneau disponible pour votre examen : "
                        f"{options[0]}. Est-ce que cet horaire vous conviendrait ?")
        elif len(options) == 2:
            question = ("Pour votre examen, deux créneaux sont disponibles : "
                        f"{options[0]} ou {options[1]}. "
                        "Lequel préférez-vous : le premier ou le deuxième ?")
        else:
            question = ("Pour votre examen, voici les créneaux disponibles : "
                        + '; '.join(options)
                        + '. Dites le premier, le deuxième, le troisième, '
                        'ou précisez la date et l’heure souhaitées.')
        return self._rep('SLOTS_PROPOSED', question, slots=self.creneaux_proposes)
